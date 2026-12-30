# Sentinel real hardware integration report

**Date** 11 December 2026  
**Local site** http://127.0.0.1:5100  
**Result** Live connectivity and the 120-second camera run passed. Actuation and operator-assisted tests are pending.

## Motor-control root cause

The persisted default selected Live Camera + Simulated Hardware. Flask's robot command and speed handlers routed to the Python simulator in that mode, so button presses could show movement without a request reaching the ESP32. The physical motor path beyond the HTTP API remains unverified.

The website now requires explicit controller activation and a current control revision for movement. The Python client serializes control commands and heartbeat renewals, uses firmware revision checks, includes the boot token when telemetry provides one, and drops the control lease on failure. Existing firmware handles autonomous navigation. The installed V12 controller reports speed support but omits the endpoint from telemetry. This left the Sentinel slider disabled. The ESP32's built-in UI revealed the exact POST route and payload, and Sentinel now uses that verified contract for V12. The slider sends on commit and shows firmware-confirmed speed and duty. Zero speed first issues STOP.

## Firmware compatibility and design

- Live GET requests verified SENTINEL-V12-PWM. The controller's built-in web page sends POST /api/command with command, duration_ms, continuous, expected_revision and expected_boot. It names heartbeat and manual_heartbeat for lease renewal. The built-in PWM slider posts JSON containing only speed_percent to POST /api/robot/speed. Endpoint and payload discovery used read-only requests. POST responses remain untested on physical hardware.
- The V12 compatibility change touched robot.py, tests/test_sentinel.py and README.md. Both targeted PWM regression tests passed, including the new exact-route and exact-payload test for V12 telemetry without an advertised route.
- The Flask site retains the Sentinel sidebar, branding, theme, dashboard, registration, people, events, robot, and settings pages. Reviewed the local diff against `origin/main` at `d911c04`. The firmware directory has no diff against that baseline.
- Simulated rover modes, fake sensors, virtual LCD, fake telemetry and the simulation APIs were removed from production. Test fixtures are kept in `tests/`.
- Normal and Simulated Thermal View use the same ESP32 capture and AI overlay pipeline. Thermal view applies the existing visible-light color map and provides no temperature measurements. Viewing controls continue to support fit, original size, zoom, rotation and fullscreen.
- Modified `app.py`, `camera.py`, `robot.py`, `storage.py`, `static/app.js`, `static/style.css`, `templates/index.html`, `README.md`, and `tests/test_web.py`. Updated the local `tests/test_sentinel.py`, moved the simulator to `tests/simulation_fixture.py`, and moved synthetic capture into `tests/camera_fixture.py`. This report records the current run.

## Automated and local results

| Check | Status | Evidence |
|---|---|---|
| Python suite | PASS | 48 tests passed. Includes camera lifecycle and view switching, fixture streaming in Edge, unique-frame inference, model loading and inference, movement request formatting, delayed heartbeat vs. STOP, and PWM 0/25/50/75/100% with mock firmware confirmation. |
| Dependency and source checks | PASS | Existing Python 3.11 environment, `pip check`, JavaScript syntax check, and `git diff --check`. YuNet, SFace, YOLOv8n, and YOLOv8n-pose weights were present. |
| Localhost and navigation | PASS | One listener on port 5100. Edge opened Dashboard, Register, Persons, Events, Robot, and Settings. Camera-view controls switched on the offline dashboard, and Robot reported unknown movement and disabled speed. No page or console errors in the final six-page check. |
| Settings and SQLite | PASS | Confirmed retired keys were removed. The 12 existing event rows, persons table, and embeddings table matched the pre-migration SQLite backup. Integrity check returned `ok`. Evidence files stayed in place. |
| Firmware and deployment | PASS | No firmware edits or uploads, Wi-Fi changes, or Git pushes. |

## Real ESP32 and operator acceptance

The laptop was connected to Airtel_Hari_1975 on Wi-Fi 2 at 10.100.122.150/24 with gateway 10.100.122.189. Initial checks showed only the gateway and no responding rover endpoint. The rover subsequently responded at the saved address, 10.100.122.155. Live telemetry reported that address and the expected stream URL. Sentinel already had matching IP, robot and camera settings, so no persisted values needed changing.

| Check | Status | Evidence or prerequisite |
|---|---|---|
| Device IP, HTTP 80 and 81, firmware telemetry | PASS | After the initial timeouts, port 80 returned HTTP 200 for the built-in web page and JSON telemetry, and port 81 returned HTTP 200 with MJPEG data. Telemetry identified V12 PWM, GC2145 sensor ID 0x2145, RGB565 converted to JPEG and camera-only false. |
| Installed V12 PWM endpoint contract | PASS | The firmware-served UI specifies POST /api/robot/speed with JSON speed_percent. Telemetry reports speed_supported true and omits speed_endpoint. After the Flask restart, a read-only client using the updated adapter resolved the route and confirmed the live value of 50% with PWM duty 128. Physical PWM changes remain pending. |
| Normal and Simulated Thermal live views and 120-second stream | PASS | Edge decoded live video for 121.0 seconds with 114 successful samples, switched to thermal at 20.4 seconds and back to normal at 80.4 seconds, and kept the same MJPEG source. The native frame was 160×120 and the displayed frame was 480×360. After startup the sampled capture and server MJPEG delivery rates were about 4.3 FPS. Sampled inference was 3.7–5.0 FPS, frame age 31–234 ms, receive latency 218–250 ms and inference time 78–156 ms. No browser page errors or disconnected samples were observed. |
| Live camera stop and reconnect | PASS | The stop API returned Disconnected. The immediate reconnect encountered a single-client “stream busy” response. A subsequent reconnect restored fresh 160×120 video. |
| Live AI model inference | PASS | Live camera frames advanced and inference reported 3.7–5.0 FPS during the run. |
| Live AI task accuracy and face registration/recognition | NOT TESTED | Requires consenting volunteers and suitable test objects. |
| Read-only ultrasonic, combined GPIO15 and LCD telemetry | PASS | Sonar reported approximately 2.6 cm, GPIO15 reported no active anomaly, and firmware reported LCD ready at I2C address 0x27 with zero errors. Distance accuracy and visual LCD output remain unconfirmed. |
| Physical manual directions, continuous motion, STOP, PWM presets and emergency stop/reset | BLOCKED | Awaiting confirmation that all four wheels are lifted, the cutoff is within reach and the operator is ready to observe. No motor commands were sent. |
| Autonomous navigation, sonar accuracy and obstacle avoidance | BLOCKED | Requires separate autonomous approval, a supervised clear area and operator-placed reference obstacles. |
| Temperature-only, metal-only, both inputs, LCD display, alert sound, screenshot and SQLite anomaly event | BLOCKED | Requires operator assistance and confirmation of safe GPIO15 output compatibility and voltage levels. |
| Watchdog, connection-loss response and ten-minute combined run | NOT TESTED | Requires supervised, approved physical testing. |

Firmware telemetry kept the same boot identifier throughout the sampled run, with advancing uptime and frames sent (26 to 642). The reported stream disconnect/error counter stayed at 1 across the sampled interval. Free heap moved from 159,156 to 158,668 bytes. These samples do not establish long-run memory stability.

The verified PWM compatibility fix is in Sentinel's HTTP client. The observed contract required no ESP32 firmware, Wi-Fi, or website design changes.

## Motor-control follow-up

The operator reported physical motor movement through the original Explorer Rover page. At the start of this follow-up, the live ESP32 reported manual mode, stopped movement, configured speed 54%, PWM duty 138/255, effective PWM duty zero and ultrasonic distance 2.6068 cm.

| Control | Explorer Rover contract | Sentinel behavior |
|---|---|---|
| Forward, backward, left, right | POST /api/command with the direction in `command`, `duration_ms: 500`, `continuous: true`, and the current `expected_revision` and `expected_boot` | Same payload. Reject stale revision or boot, and renew only a firmware-confirmed lease. Manual availability has no sonar-distance cutoff. |
| STOP, manual mode, emergency stop | POST /api/command with `stop`, `manual`, or `estop`, `duration_ms: 500`, `continuous: false`, and no revision guard | Same payload on V12 after telemetry identification. The local lease is cleared before sending each of these commands. STOP and emergency stop remain available from the Robot panel when activation or telemetry fails. |
| Autonomous and emergency reset | POST /api/command with `autonomous` or `reset`, `duration_ms: 500`, `continuous: false`, and the current revision and boot | Same guarded payload. Autonomous requires operator confirmation in the interface and firmware availability. Reset does not renew movement. |
| Sustained movement | The built-in page schedules the active loop at 450 ms and sends `manual_heartbeat` or `heartbeat` with the acknowledged revision and boot | The Sentinel worker uses a 450 ms cadence and the same request fields. It drops the lease on rejection, communication loss or loss of control-page activity. |
| PWM slider | POST /api/robot/speed with JSON `speed_percent`; the endpoint is not advertised in telemetry | Uses the verified route for V12. A zero request issues STOP first. Displayed speed and duty come from telemetry. |
| Explicit rejection | Firmware JSON can carry a rejection reason in a non-2xx response | Sentinel retains the response and displays the firmware reason in the Robot panel. A rejected drive clears the lease without misreporting a transport outage. |

- **PASS** All 50 automated tests passed after the control changes. The V12 regression checks exact drive and heartbeat payloads and preservation of a firmware JSON rejection. The test fixtures do not establish physical wheel motion.
- **PASS** Flask was restarted on localhost:5100. The Robot panel has a Connect Controller action using the existing activation route.
- **PASS** The Robot panel displayed the live connection failure in Edge and kept movement and PWM controls disabled. No browser page errors were observed.
- **BLOCKED** Successful live Connect Controller verification after restart. Sentinel returned HTTP 409 with a rover timeout, and four direct read-only telemetry retries to 10.100.122.155 also timed out. Windows reported the Wi-Fi neighbor entry as incomplete.
- **BLOCKED** Live actuation is pending the operator's wheels-up and cutoff confirmation. No movement, STOP, emergency stop, or PWM command was sent by Sentinel during this follow-up.
