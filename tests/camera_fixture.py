import cv2
import numpy as np
import time

class SimulatedVideoCapture:
    """Synthetic surveillance camera source for Full Software Simulation mode."""

    def __init__(self, width=640, height=360):
        self.width = width
        self.height = height
        self._opened = True
        self._frame_idx = 0
        self.last_latency_ms = 5.0

    def isOpened(self):
        return self._opened

    def set(self, _property, _value):
        return True

    def read(self):
        if not self._opened:
            return False, None
        time.sleep(0.066)
        self._frame_idx += 1
        frame = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        frame[:] = (22, 28, 38)
        # Subtle grid lines
        for gx in range(0, self.width, 80):
            cv2.line(frame, (gx, 0), (gx, self.height), (34, 46, 62), 1)
        for gy in range(0, self.height, 60):
            cv2.line(frame, (0, gy), (self.width, gy), (34, 46, 62), 1)
        # Moving patrol marker
        cx = int(90 + ((self._frame_idx * 4) % (self.width - 180)))
        cy = int(self.height * 0.56)
        cv2.rectangle(frame, (cx - 24, cy - 60), (cx + 24, cy + 60), (50, 170, 150), 2)
        cv2.circle(frame, (cx, cy - 75), 16, (50, 170, 150), 2)
        cv2.putText(frame, 'SIMULATED CAMERA FEED (NO HARDWARE)', (18, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (120, 235, 212), 2)
        stamp = time.strftime('%Y-%m-%d %H:%M:%S')
        cv2.putText(frame, f'FRAME {self._frame_idx:05d} | {stamp}', (18, self.height - 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (160, 180, 200), 1)
        return True, frame

    def release(self):
        self._opened = False


