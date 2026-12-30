"""Client for the ESP32 Rover HTTP control and telemetry API."""
import json
import math
import threading
import time
import urllib.error
import urllib.request


class ControllerRejected(RuntimeError):
    """A reachable controller explicitly rejected an operation."""


class Robot:
    COMMANDS = {'forward', 'backward', 'left', 'right', 'stop', 'manual', 'autonomous', 'estop', 'reset'}
    MOTION = {'forward', 'backward', 'left', 'right'}
    GUARDED = MOTION | {'autonomous', 'reset'}
    SAFETY_COMMANDS = {'stop', 'estop', 'manual'}
    TELEMETRY_FIELDS = ('camera_ready', 'network_ready', 'video_recent', 'distance_cm', 'mode',
                        'movement', 'emergency', 'control_revision')

    def __init__(self):
        self.lock = threading.RLock()
        self.request_lock = threading.Lock()
        self.command_lock = threading.RLock()
        self.url = ''
        self.enabled = False
        self.connected = False
        self.camera_only_firmware = False
        self.mode = 'manual'
        self.last = 'stop'
        self.error = ''
        self.telemetry = None
        self.telemetry_at = 0.0
        self.lease_command = None
        self.lease_revision = None
        self.control_client_seen = 0.0
        self.firmware_response = None
        self._command_epoch = 0
        self._closed = threading.Event()
        self._heartbeat = threading.Thread(target=self._heartbeat_loop, name='rover-heartbeat', daemon=True)
        self._heartbeat.start()

    @staticmethod
    def _base_url(url):
        value = (url or '').rstrip('/')
        for suffix in ('/api/command', '/api/telemetry', '/api'):
            if value.lower().endswith(suffix):
                value = value[:-len(suffix)].rstrip('/')
                break
        return value

    def set_url(self, url):
        with self.command_lock:
            self._set_url(url)

    def _set_url(self, url):
        url = self._base_url(url)
        with self.lock:
            changed = url != self.url
            if not changed:
                return
            old = self.url if self.enabled else None
            self.url = url
            self.enabled = False
            self.connected = False
            self.camera_only_firmware = False
            self.telemetry = None
            self.telemetry_at = 0
            self.error = ''
            self.lease_command = None
            self.lease_revision = None
            self.control_client_seen = 0.0
            self.firmware_response = None
            self._command_epoch += 1
        if changed and old:
            try:
                self._request(old + '/api/command', {'command': 'stop', 'duration_ms': 0}, timeout=.8)
            except Exception:
                pass

    def _request(self, url, payload=None, timeout=1.2):
        data = None if payload is None else json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(url, data=data,
            headers={'Content-Type': 'application/json'} if data is not None else {},
            method='POST' if data is not None else 'GET')
        with self.request_lock:
            try:
                with urllib.request.urlopen(req, timeout=timeout) as response:
                    raw = response.read(65536)
            except urllib.error.HTTPError as error:
                if payload is None:
                    raise
                with error:
                    try:
                        result = json.load(error)
                    except (ValueError, UnicodeError):
                        raise error
                if isinstance(result, dict) and result.get('ok') is False:
                    return result
                raise
        result = json.loads(raw.decode('utf-8'))
        if not isinstance(result, dict):
            raise RuntimeError('Controller returned invalid JSON')
        return result

    @staticmethod
    def _is_camera_only(data):
        if not isinstance(data, dict):
            return False
        hw = str(data.get('hardware') or '').upper()
        fw = str(data.get('firmware') or '').upper()
        return (data.get('camera_only') is True or
                data.get('robot_control_available') is False or
                data.get('motor_control_available') is False or
                'CAMERA_ONLY' in hw or 'CAMERA-ONLY' in fw or 'CAMERA_ONLY' in fw)

    @staticmethod
    def _valid_telemetry(data):
        return isinstance(data, dict) and all(k in data for k in Robot.TELEMETRY_FIELDS)

    @staticmethod
    def _normalize_anomaly_fields(data):
        if not isinstance(data, dict) or 'anomaly_detected' not in data or data.get('anomaly_detected') is None:
            return {
                'anomaly_supported': False,
                'anomaly_detected': None,
                'anomaly_status': 'UNAVAILABLE',
                'anomaly_source': 'UNAVAILABLE',
            }
        detected = bool(data['anomaly_detected'])
        status = data.get('anomaly_status') or ('ANOMALY DETECTED' if detected else 'SYSTEM NORMAL')
        source = data.get('anomaly_source') or 'SHARED GPIO15'
        return {
            'anomaly_supported': True,
            'anomaly_detected': detected,
            'anomaly_status': str(status),
            'anomaly_source': str(source),
        }

    def refresh_telemetry(self, force=False):
        with self.command_lock:
            return self._refresh_telemetry(force)

    def _refresh_telemetry(self, force):
        with self.lock:
            url = self.url
            enabled = self.enabled
        if not url or (not enabled and not force):
            return self.status()
        try:
            data = self._request(url + '/api/telemetry')
            if self._is_camera_only(data):
                with self.lock:
                    self.camera_only_firmware = True
                    self.connected = False
                    self.enabled = False
                    self.telemetry = None
                    self.telemetry_at = 0
                    self.lease_command = None
                    self.lease_revision = None
                    self.error = 'Camera-only firmware detected; physical robot movement is disabled'
                return self.status()
            if not self._valid_telemetry(data):
                raise RuntimeError('Controller telemetry is missing required firmware fields')
            normalized = dict(data) | self._normalize_anomaly_fields(data)
            with self.lock:
                self.camera_only_firmware = False
                previous = self.telemetry or {}
                if previous.get('boot_id') != normalized.get('boot_id') and previous:
                    self.enabled = False
                    self.lease_command = None
                    self.lease_revision = None
                self.telemetry = normalized
                self.telemetry_at = time.monotonic()
                self.connected = True
                self.error = ''
                self.mode = normalized['mode'] if normalized['mode'] in ('manual', 'autonomous') else self.mode
                self.last = normalized.get('movement') or 'stop'
                if self.lease_command and normalized.get('control_revision') != self.lease_revision:
                    self.lease_command = None
                    self.lease_revision = None
            return self.status()
        except Exception as exc:
            is_cam_only_http = isinstance(exc, urllib.error.HTTPError) and exc.code in (404, 405, 501)
            with self.lock:
                self.camera_only_firmware = is_cam_only_http
                self.connected = False
                self.enabled = False
                self.error = ('Camera-only firmware (no /api/telemetry control endpoint); movement disabled'
                              if is_cam_only_http else f'{type(exc).__name__}: {exc}')
                self.telemetry = None
                self.telemetry_at = 0
                self.lease_command = None
                self.lease_revision = None
            return self.status()

    def test_connection(self):
        return self.refresh_telemetry(force=True)

    def connect(self):
        with self.command_lock:
            return self._connect()

    def _connect(self):
        """Explicitly enable hardware polling after the operator requests it."""
        with self.lock:
            if not self.url:
                self.error = 'Robot Controller API URL is not configured'
                self.enabled = False
                return self.status()
            self.enabled = True
        result = self.refresh_telemetry()
        if not result.get('reachable'):
            with self.lock:
                self.enabled = False
            return self.status()
        return result

    def disconnect(self):
        with self.command_lock:
            return self._disconnect()

    def _disconnect(self):
        """Disable polling and issue a safe stop if a live controller is present."""
        with self.lock:
            url = self.url
            should_stop = bool(self.enabled and self.connected and url and not self.camera_only_firmware)
            self.enabled = False
            self.lease_command = None
            self.lease_revision = None
            self.control_client_seen = 0.0
            self._command_epoch += 1
        if should_stop:
            try:
                reply = self._request(url + '/api/command', {'command': 'stop', 'duration_ms': 0})
                if reply.get('ok') is not True:
                    raise RuntimeError(reply.get('error') or 'Controller rejected stop')
            except Exception as exc:
                with self.lock:
                    self.error = f'Stop during disconnect failed: {type(exc).__name__}: {exc}'
        with self.lock:
            self.connected = False
            self.telemetry = None
            self.telemetry_at = 0.0
        return self.status()

    def touch_control_client(self):
        """Mark the browser control page alive; leases expire when its polling stops."""
        with self.lock:
            self.control_client_seen = time.monotonic()

    def speed_path(self, telemetry):
        if telemetry.get('firmware') == 'SENTINEL-V12-PWM':
            # The device's built-in slider posts here without advertising the route in telemetry.
            return '/api/robot/speed'
        path = telemetry.get('speed_endpoint')
        if isinstance(path, str) and path.startswith('/api/') and all(
                part and part.replace('_', '').replace('-', '').isalnum() for part in path[5:].split('/')):
            return path
        return None

    def status(self):
        with self.lock:
            fresh = self.telemetry is not None and time.monotonic() - self.telemetry_at < 1.8
            t = dict(self.telemetry) if fresh else None
            reachable = bool(self.connected and fresh)
            connected = bool(self.enabled and reachable and t and t.get('network_ready') and not self.camera_only_firmware)
            safety_ready = bool(connected and t.get('camera_ready') and not t.get('emergency'))
            anomaly = self._normalize_anomaly_fields(t) if t else {
                'anomaly_supported': False,
                'anomaly_detected': None,
                'anomaly_status': 'UNAVAILABLE',
                'anomaly_source': 'UNAVAILABLE',
            }
            return {
                'mode': t.get('mode') if t else None,
                'last': t.get('movement') if t else None,
                'movement': t.get('movement') if t else None,
                'configured': bool(self.url), 'connected': connected,
                'enabled': self.enabled,
                'reachable': reachable,
                'camera_only_firmware': self.camera_only_firmware,
                'error': self.error,
                'firmware_response': self.firmware_response,
                'safety_command_available': bool(self.url and not self.camera_only_firmware),
                'speed_available': bool(connected and t.get('speed_supported') is True and self.speed_path(t)),
                'safety_ready': safety_ready,
                'manual_available': bool(safety_ready and t.get('mode') == 'manual' and t.get('speed_percent') != 0),
                'autonomous_available': bool(safety_ready and t.get('auto_available') and t.get('speed_percent') != 0),
                'anomaly_supported': anomaly['anomaly_supported'],
                'anomaly_detected': anomaly['anomaly_detected'],
                'anomaly_status': anomaly['anomaly_status'],
                'anomaly_source': anomaly['anomaly_source'],
                'telemetry': t,
            }

    def _send_command(self, command, continuous=False, revision=None, boot=None):
        heartbeat = command in {'heartbeat', 'manual_heartbeat'}
        with self.command_lock:
            return self._execute_command(command, continuous, revision, heartbeat, boot)

    def _execute_command(self, command, continuous=False, revision=None, is_heartbeat=False, boot=None):
        with self.lock:
            url = self.url
            telemetry = self.telemetry
            fresh = telemetry is not None and time.monotonic() - self.telemetry_at < 1.8
            if not url:
                raise RuntimeError('Configure the controller and connect hardware before sending commands')
            if self.camera_only_firmware:
                raise RuntimeError('Camera-only firmware detected; physical movement is disabled')
            if not self.enabled and command not in self.SAFETY_COMMANDS:
                raise RuntimeError('Connect hardware explicitly before sending commands')
            if is_heartbeat and (self.lease_command != command or self.lease_revision != revision or
                                 time.monotonic() - self.control_client_seen >= 1.7):
                return self.status()
            if not is_heartbeat:
                self._command_epoch += 1
            epoch = self._command_epoch
            if command in self.GUARDED:
                if not fresh or not self.connected:
                    raise RuntimeError('Verify the controller connection with current telemetry')
                if revision is not None and revision != telemetry.get('control_revision'):
                    raise RuntimeError('Controller state changed; retry with current telemetry')
                if boot is not None and boot != telemetry.get('boot_id'):
                    raise RuntimeError('Controller rebooted; verify it before retrying')
            if command in self.MOTION or command == 'autonomous':
                if not telemetry.get('camera_ready') or not telemetry.get('network_ready') or telemetry.get('emergency'):
                    raise RuntimeError('Movement blocked: camera, network, or emergency-stop safety check failed')
                if telemetry.get('speed_percent') == 0:
                    raise RuntimeError('Set a nonzero speed before moving')
                if command == 'autonomous' and not telemetry.get('auto_available'):
                    raise RuntimeError('Autonomous mode is unavailable until fresh sonar and all safety checks pass')
                if command in self.MOTION and telemetry.get('mode') != 'manual':
                    raise ValueError('Switch to manual mode before moving')
            revision = telemetry.get('control_revision') if revision is None and telemetry else revision
            boot = telemetry.get('boot_id') if telemetry else None
            v12 = bool(telemetry and telemetry.get('firmware') == 'SENTINEL-V12-PWM')
            if command in self.SAFETY_COMMANDS or command == 'reset':
                self.lease_command = None
                self.lease_revision = None
        body = {'command': command, 'duration_ms': 500 if continuous or v12 else 0}
        if continuous or v12:
            body['continuous'] = continuous
        if revision is not None and command not in self.SAFETY_COMMANDS:
            body['expected_revision'] = int(revision)
            if boot is not None:
                body['expected_boot'] = boot
        try:
            reply = self._request(url + '/api/command', body)
            self._record_firmware_response(reply, 'Controller rejected the command')
            if boot is not None and reply.get('boot_id', boot) != boot:
                raise RuntimeError('Controller rebooted; verify it before moving')
            if v12 and (
                (command in self.MOTION | {'manual_heartbeat'} and not reply.get('manual_continuous'))
                or (command in {'autonomous', 'heartbeat'} and reply.get('mode') != 'autonomous')
            ):
                raise RuntimeError(reply.get('status') or 'Firmware did not confirm the drive lease')
        except ControllerRejected:
            raise
        except Exception as exc:
            with self.lock:
                if not is_heartbeat or self._command_epoch == epoch:
                    self.connected = False
                    self.enabled = False
                    self.telemetry = None
                    self.error = f'{type(exc).__name__}: {exc}'
                    self.lease_command = None
                    self.lease_revision = None
            raise
        with self.lock:
            # Never let a delayed heartbeat response override a newer STOP/mode/direction command.
            if is_heartbeat and (self._command_epoch != epoch or self.lease_command != command):
                return self.status()
            self.connected = True
            self.error = ''
            self.mode = reply.get('mode', self.mode)
            self.last = reply.get('movement', command)
            if reply.get('control_revision') is not None:
                revision_out = int(reply['control_revision'])
                self.telemetry = dict(self.telemetry or {}) | reply
                self.telemetry['control_revision'] = revision_out
                self.telemetry['mode'] = self.mode
                self.telemetry['movement'] = self.last
            else:
                revision_out = revision
            if command in {'stop', 'manual', 'estop', 'reset'}:
                self.lease_command = None
                self.lease_revision = None
            elif command in self.MOTION or command == 'autonomous':
                self.lease_command = 'heartbeat' if command == 'autonomous' else 'manual_heartbeat'
                self.lease_revision = revision_out
            return self.status()

    def command(self, command, revision=None, boot=None):
        if not isinstance(command, str) or command not in self.COMMANDS:
            raise ValueError('Invalid command')
        return self._send_command(command, continuous=command in self.MOTION, revision=revision, boot=boot)

    def _record_firmware_response(self, reply, fallback):
        with self.lock:
            self.firmware_response = dict(reply)
            if reply.get('ok') is True:
                return
            self.lease_command = None
            self.lease_revision = None
            self.error = reply.get('error') or fallback
        raise ControllerRejected(self.error)

    def set_speed(self, speed_percent):
        """Send speed to hardware controller ONLY when explicitly connected and speed_supported is True."""
        try:
            value = float(speed_percent)
        except (TypeError, ValueError) as error:
            raise ValueError('Speed must be between 0 and 100 percent') from error
        if isinstance(speed_percent, bool) or not math.isfinite(value) or not 0 <= value <= 100:
            raise ValueError('Speed must be between 0 and 100 percent')
        pct = round(value)
        with self.command_lock:
            with self.lock:
                url = self.url
                telemetry = self.telemetry
                fresh = telemetry is not None and time.monotonic() - self.telemetry_at < 1.8
                if not url or not self.enabled or not self.connected or not fresh:
                    raise RuntimeError('Connect and verify hardware controller before setting physical speed')
                path = self.speed_path(telemetry)
                if telemetry.get('speed_supported') is not True or path is None:
                    raise RuntimeError('PWM speed endpoint is unavailable in firmware telemetry')
            if pct == 0:
                self.command('stop')
            try:
                payload = {'speed_percent': pct}
                if telemetry.get('firmware') != 'SENTINEL-V12-PWM':
                    payload['pwm_duty'] = round(pct * 255 / 100)
                reply = self._request(url + path, payload)
                self._record_firmware_response(reply, 'Controller rejected speed update')
                result = self._refresh_telemetry(force=True)
                measured = result.get('telemetry') or {}
                if measured.get('speed_percent') != pct or measured.get('pwm_duty') is None:
                    raise RuntimeError('Controller telemetry did not confirm the requested speed')
                return result
            except ControllerRejected:
                raise
            except Exception:
                with self.lock:
                    self.enabled = False
                    self.connected = False
                    self.telemetry = None
                    self.lease_command = None
                    self.lease_revision = None
                raise

    def _heartbeat_loop(self):
        while not self._closed.wait(.45):
            with self.lock:
                command = self.lease_command
                revision = self.lease_revision
                url = self.url
                active = self.telemetry is not None and time.monotonic() - self.telemetry_at < 2.0
                client_active = time.monotonic() - self.control_client_seen < 1.7
            if not command or not url:
                continue
            if not active or not client_active:
                with self.lock:
                    if self.lease_command == command and self.lease_revision == revision:
                        self.lease_command = None
                        self.lease_revision = None
                continue
            try:
                self._send_command(command, revision=revision)
            except Exception:
                # The firmware's 2.5-second lease is the fail-safe; never resume after link loss.
                with self.lock:
                    self.lease_command = None
                    self.lease_revision = None

    def close(self):
        self._closed.set()
