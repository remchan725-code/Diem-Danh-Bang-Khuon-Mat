import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "FaceID-Client"))

import camera_worker
from tools import liveness_lab as lab
from tools import pad_calibration as pad


class SharedCameraSelectionTests(unittest.TestCase):
    def test_chon_camera_accepts_webcam_and_droidcam_and_rejects_invalid(self):
        devices = [(0, "Web Camera"), (1, "DroidCam Video")]
        self.assertEqual(camera_worker.chon_camera_theo_chi_so(devices, 0), (0, "Web Camera"))
        self.assertEqual(camera_worker.chon_camera_theo_chi_so(devices, 1), (1, "DroidCam Video"))
        with self.assertRaises(ValueError):
            camera_worker.chon_camera_theo_chi_so(devices, 2)
        with self.assertRaises(ValueError):
            camera_worker.chon_camera_theo_chi_so([], 0)

    def test_lay_danh_sach_camera_without_default_returns_empty_when_none(self):
        fake_cap = Mock()
        fake_cap.isOpened.return_value = False
        with patch("PyQt6.QtMultimedia.QMediaDevices.videoInputs", return_value=[]), \
             patch("camera_worker.cv2.VideoCapture", return_value=fake_cap):
            self.assertEqual(camera_worker.lay_danh_sach_camera(cho_phep_mac_dinh=False), [])
            self.assertEqual(
                camera_worker.lay_danh_sach_camera(cho_phep_mac_dinh=True),
                [(0, "Camera 0 (Mặc định)")],
            )

    def test_camera_worker_routes_webcam_to_opencv_and_droidcam_to_qt(self):
        dev_web = Mock()
        dev_web.description.return_value = "Web Camera"
        dev_droid = Mock()
        dev_droid.description.return_value = "DroidCam Video"

        w_web = camera_worker.CameraWorker(1, lambda *_: {}, camera_id=0, khoang_cach_giay=1, tre_khoi_dong_giay=3.0)
        with patch("PyQt6.QtMultimedia.QMediaDevices.videoInputs", return_value=[dev_web, dev_droid]), \
             patch.object(w_web, "_doc_opencv") as open_cv, \
             patch.object(w_web, "_doc_droidcam") as open_droid:
            w_web.run()
        open_cv.assert_called_once()
        open_droid.assert_not_called()

        w_droid = camera_worker.CameraWorker(1, lambda *_: {}, camera_id=1)
        with patch("PyQt6.QtMultimedia.QMediaDevices.videoInputs", return_value=[dev_web, dev_droid]), \
             patch.object(w_droid, "_doc_opencv") as open_cv2, \
             patch.object(w_droid, "_doc_droidcam") as open_droid2:
            w_droid.run()
        open_droid2.assert_called_once_with(dev_droid)
        open_cv2.assert_not_called()

    def test_startup_delay_defers_first_api_call_until_ready(self):
        calls = []
        worker = camera_worker.CameraWorker(
            1,
            lambda ca, b64: calls.append(ca) or {"ok": True},
            camera_id=0,
            khoang_cach_giay=1.0,
            tre_khoi_dong_giay=3.0,
        )
        frame = np.zeros((32, 32, 3), dtype=np.uint8)
        with patch("camera_worker.time.monotonic", side_effect=[100.0, 101.0, 102.5, 103.0]):
            worker._lan_gui = 100.0 + worker.tre_khoi_dong_giay - worker.khoang_cach_giay
            worker._xu_ly_frame(frame)  # t=100.0 -> skip
            worker._xu_ly_frame(frame)  # t=101.0 -> skip
            worker._xu_ly_frame(frame)  # t=102.5 -> skip
            worker._xu_ly_frame(frame)  # t=103.0 -> send!
        self.assertEqual(len(calls), 1)

    def test_reports_separate_results_by_camera_device(self):
        pad_rows = [
            dict(session="s1", device="Web Camera", model="anti-spoof-mn3", light="normal",
                 kind="live", samples=[dict(score=0.9)] * pad.N),
            dict(session="s1", device="DroidCam Video", model="anti-spoof-mn3", light="normal",
                 kind="live", samples=[dict(score=0.9)] * pad.N),
        ]
        compared = list(pad.compare(pad_rows, [0.5]))
        self.assertEqual({r["device"] for r in compared}, {"Web Camera", "DroidCam Video"})

        lab_rows = [
            dict(kind="live", device="Web Camera", light="normal", threshold=0.4, outcome="passed"),
            dict(kind="live", device="DroidCam Video", light="normal", threshold=0.4, outcome="passed"),
        ]
        lines = list(lab.summary(lab_rows))
        self.assertEqual(len(lines), 2)
        self.assertTrue(any("Web Camera" in line for line in lines))
        self.assertTrue(any("DroidCam Video" in line for line in lines))

    def test_pad_calibration_gui_opens_with_webcam_without_droidcam(self):
        from PyQt6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        with patch.object(pad.lab.core.passive, "session"), \
             patch.object(pad.lab.core, "load_ai_model"), \
             patch("camera_worker.lay_danh_sach_camera", return_value=[(0, "Web Camera")]), \
             patch.object(app, "exec", return_value=0) as exec_mock:
            pad.collect(0, "print")
        exec_mock.assert_called_once()
