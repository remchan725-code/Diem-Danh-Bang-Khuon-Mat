import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "FaceID-Backend"))
sys.path.insert(0, str(ROOT / "FaceID-Client"))

import camera_worker
from ai_service import insightface_run as core
from ai_service import passive, runtime_providers as rp


class RuntimeProvidersTests(unittest.TestCase):
    def test_auto_prefers_cuda_rocm_dml_then_cpu_fallback(self):
        self.assertEqual(
            rp.resolve_providers("auto", ["CUDAExecutionProvider", "CPUExecutionProvider"]),
            ["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        self.assertEqual(
            rp.resolve_providers("auto", ["DmlExecutionProvider", "CPUExecutionProvider"]),
            ["DmlExecutionProvider", "CPUExecutionProvider"],
        )
        self.assertEqual(
            rp.resolve_providers("auto", ["ROCMExecutionProvider", "CPUExecutionProvider"]),
            ["ROCMExecutionProvider", "CPUExecutionProvider"],
        )
        self.assertEqual(
            rp.resolve_providers("auto", ["CPUExecutionProvider"]),
            ["CPUExecutionProvider"],
        )

    def test_cpu_mode_ignores_gpu_even_when_present(self):
        self.assertEqual(
            rp.resolve_providers("cpu", ["CUDAExecutionProvider", "DmlExecutionProvider", "CPUExecutionProvider"]),
            ["CPUExecutionProvider"],
        )

    def test_strict_gpu_and_vendor_modes(self):
        self.assertEqual(
            rp.resolve_providers("gpu", ["DmlExecutionProvider", "CPUExecutionProvider"]),
            ["DmlExecutionProvider"],
        )
        self.assertEqual(
            rp.resolve_providers("dml", ["DmlExecutionProvider", "CPUExecutionProvider"]),
            ["DmlExecutionProvider"],
        )
        self.assertEqual(
            rp.resolve_providers("cuda", ["CUDAExecutionProvider", "CPUExecutionProvider"]),
            ["CUDAExecutionProvider"],
        )
        with self.assertRaises(RuntimeError):
            rp.resolve_providers("gpu", ["CPUExecutionProvider"])
        with self.assertRaises(RuntimeError):
            rp.resolve_providers("cuda", ["DmlExecutionProvider", "CPUExecutionProvider"])
        with self.assertRaises(RuntimeError):
            rp.resolve_providers("dml", ["CUDAExecutionProvider", "CPUExecutionProvider"])
        with self.assertRaises(ValueError):
            rp.resolve_providers("vulkan", ["CPUExecutionProvider"])

    def test_gui_device_options_reflect_available_backend(self):
        cuda_opts = dict(rp.gui_device_options(["CUDAExecutionProvider", "CPUExecutionProvider"]))
        self.assertIn("NVIDIA CUDA", cuda_opts["auto"])
        self.assertIn("NVIDIA CUDA", cuda_opts["gpu"])

        dml_opts = dict(rp.gui_device_options(["DmlExecutionProvider", "CPUExecutionProvider"]))
        self.assertIn("DirectML", dml_opts["auto"])
        self.assertIn("DirectML", dml_opts["gpu"])

        cpu_opts = dict(rp.gui_device_options(["CPUExecutionProvider"]))
        self.assertIn("chỉ có CPU", cpu_opts["auto"])
        self.assertIn("Chưa khả dụng", cpu_opts["gpu"])

    def test_load_ai_model_switches_device_and_blocks_silent_gpu_fallback(self):
        fake_det_gpu = Mock()
        fake_det_gpu.session.get_providers.return_value = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        fake_model_gpu = Mock(det_model=fake_det_gpu, models={"recognition": fake_det_gpu})

        fake_det_cpu = Mock()
        fake_det_cpu.session.get_providers.return_value = ["CPUExecutionProvider"]
        fake_model_cpu = Mock(det_model=fake_det_cpu, models={"recognition": fake_det_cpu})
        mixed = Mock(det_model=fake_det_gpu, models={"recognition": fake_det_cpu})

        prev_app, prev_dev, prev_prov = core.app_ai, core._loaded_device, core._active_provider
        self.addCleanup(setattr, core, "app_ai", prev_app)
        self.addCleanup(setattr, core, "_loaded_device", prev_dev)
        self.addCleanup(setattr, core, "_active_provider", prev_prov)
        core.app_ai = None
        core._loaded_device = None

        with patch.object(rp, "available_providers", return_value=["CUDAExecutionProvider", "CPUExecutionProvider"]), \
             patch("insightface.app.FaceAnalysis", side_effect=[fake_model_gpu, fake_model_cpu, fake_model_cpu]) as fa:
            self.assertEqual(core.load_ai_model("auto"), "CUDAExecutionProvider")
            self.assertEqual(fa.call_count, 1)
            self.assertEqual(fa.call_args.kwargs["allowed_modules"], ["detection", "recognition"])
            # Same mode uses cached model without reloading.
            self.assertEqual(core.load_ai_model("auto"), "CUDAExecutionProvider")
            self.assertEqual(fa.call_count, 1)
            # Switching to CPU reloads with ctx_id=-1.
            self.assertEqual(core.load_ai_model("cpu"), "CPUExecutionProvider")
            fake_model_cpu.prepare.assert_called_with(ctx_id=-1, det_size=(640, 640))
            # Strict GPU mode rejects silent fallback to CPU.
            with self.assertRaises(RuntimeError):
                core.load_ai_model("gpu")
            fa.side_effect = [mixed, Mock(models={})]
            with self.assertRaises(RuntimeError):
                core.load_ai_model("gpu")
            with self.assertRaisesRegex(RuntimeError, "ArcFace"):
                core.load_ai_model("auto")

    def test_passive_configure_device_clears_cache_and_rejects_silent_fallback(self):
        prev_dev = passive._DEVICE
        self.addCleanup(passive.configure_device, prev_dev)
        fake_sess = Mock()
        fake_sess.get_providers.return_value = ["CPUExecutionProvider"]
        fake_bytes = b"valid-model"
        fake_hash = passive.hashlib.sha384(fake_bytes).hexdigest()

        with patch.object(passive, "SHA384", fake_hash), \
             patch.object(Path, "read_bytes", return_value=fake_bytes), \
             patch.object(rp, "available_providers", return_value=["CUDAExecutionProvider", "CPUExecutionProvider"]), \
             patch("onnxruntime.InferenceSession", return_value=fake_sess) as inf_mock:
            passive.configure_device("cpu")
            self.assertIs(passive.session(), fake_sess)
            self.assertEqual(inf_mock.call_args.kwargs["providers"], ["CPUExecutionProvider"])
            passive.configure_device("gpu")
            with self.assertRaises(RuntimeError):
                passive.session()


class AsyncCameraWorkerTests(unittest.TestCase):
    def test_camera_preview_stays_non_blocking_during_slow_ai_call(self):
        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        preview_during_block = []
        api_started = threading.Event()
        release_api = threading.Event()
        api_calls = []

        def slow_api(ca_id, b64):
            api_calls.append(ca_id)
            api_started.set()
            release_api.wait(timeout=2.0)
            return {"ok": True}

        class FakeCapture:
            def __init__(self):
                self.count = 0

            def isOpened(self):
                return True

            def read(self):
                self.count += 1
                if self.count > 40:
                    worker.dung_lai()
                    return False, None
                return True, frame

            def release(self):
                pass

        worker = camera_worker.CameraWorker(1, slow_api, camera_id=0, khoang_cach_giay=0.01)

        def on_preview(_):
            if api_started.is_set() and not release_api.is_set():
                preview_during_block.append(time.monotonic())
                if len(preview_during_block) >= 5:
                    # Confirm strictly 1 active AI call while preview kept streaming, then stop cleanly.
                    self.assertEqual(len(api_calls), 1)
                    worker.dung_lai()
                    release_api.set()

        worker.khung_hinh_moi.connect(on_preview)

        with patch("PyQt6.QtMultimedia.QMediaDevices.videoInputs", return_value=[]), \
             patch("camera_worker.cv2.VideoCapture", return_value=FakeCapture()):
            worker.run()

        self.assertGreaterEqual(len(preview_during_block), 5)
        self.assertEqual(len(api_calls), 1)
