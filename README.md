# Sentinel — AI Surveillance & Security Robot

A local-first security operations dashboard and rover controller built with Flask, OpenCV, Ultralytics YOLOv8, and SQLite. The server binds strictly to `127.0.0.1` (localhost only). Face matches and hazardous-object detections are probabilistic signals requiring human verification with consenting volunteers.

---

## 1. Windows Installation & Environment Setup

Requires **Python 3.11 (64-bit)** and **Git**.

```powershell
git clone https://github.com/Nandha-kumar-nk/freelance.git
cd freelance
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_models.py --face --pose
```

> **Note:** `setup_models.py --face --pose` downloads only official Ultralytics (`yolov8n.pt`, `yolov8n-pose.pt`) and OpenCV Zoo (`face_detection_yunet_2023mar.onnx`, `face_recognition_sface_2021dec.onnx`) models with SHA-256 verification. Third-party weights (`--gun`) are never downloaded automatically.

SQLite initializes automatically at `data/surveillance.db` on first startup without any external database server.

### Launching Sentinel

Double-click `START_SENTINEL.bat` or run:

```powershell
.\.venv\Scripts\python.exe app.py
```

Open `http://127.0.0.1:5100` in your browser. Set `APP_PORT` before running `app.py` to use a different localhost port.

---

## 2. Hardware Connection

Set the ESP32 stream address and controller URL in **Settings**. The default address is the last known rover IP, `10.100.122.155`. **Test Connection** reads telemetry and **Connect Controller** enables hardware commands after verification. Start the live camera separately from the dashboard.

## 3. ESP32-CAM Integration & Low-Resolution AI

- **Single Upstream Stream:** `camera.py` uses `MjpegStreamCapture` to maintain **one** HTTP MJPEG connection to `http://<esp32-ip>:81/stream` and shares decoded frames across AI inference, `/video_feed` dashboard viewers, event screenshots, and live face registration.
- **Single-Client Firmware Constraint:** The ESP32 allows only one direct streaming client at a time. Release or close the ESP32 browser camera preview before connecting Sentinel; if `:81/stream` is busy, Sentinel reports an explicit busy-stream hint instead of silently substituting synthetic video.
- **160×120 RGB565 → MJPEG Optimization:** Low-resolution ESP32-CAM frames (`160×120`) are upscaled cleanly to `480×360` for display and YuNet/YOLO input compatibility. Upscaling improves presentation and model sizing; it does **not** recover missing optical detail.
- **Supported Object Categories:** `yolov8n.pt` (COCO) detects `person` and COCO classes including `knife`, `baseball bat`, and `scissors`. It does **not** detect guns or unrepresented categories. Wrist-keypoint proximity from `yolov8n-pose.pt` indicates a *possible* hand-held object only.

---

## 4. Camera Views, Motor Control, and Anomaly Alerts

- **Simulated Thermal View** applies a color map to visible-light camera frames. It provides no temperature measurements. Normal and Simulated Thermal View share capture, AI overlays, and display controls.
- The robot page shows firmware-reported PWM, movement, sonar, and LCD status when available. PWM describes controller output. Physical wheel rotation requires observation.
- Speed commands use the verified SENTINEL-V12-PWM route or a route advertised by the controller and require telemetry confirmation. Zero speed first issues STOP. Continuous motion renews its lease while the Robot page is active. Autonomous control runs on the ESP32.
- The shared GPIO15 signal supports a combined anomaly banner with a five-second hold, optional dashboard sound, a screenshot when a frame is available, and deduplicated SQLite events.

## 5. Automated Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

See [REAL_HARDWARE_TEST_REPORT.md](REAL_HARDWARE_TEST_REPORT.md) for current integration results.
