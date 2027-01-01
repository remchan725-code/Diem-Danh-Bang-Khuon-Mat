import base64
import asyncio
import sys
from threading import BoundedSemaphore, Event
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "FaceID-Backend"))
from ai_service import insightface_run as core
import ai_core_client


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(core.app)
        self.addCleanup(self.client.close)
        self.face = SimpleNamespace(bbox=np.array([0, 0, 112, 112]), det_score=.98,
                                    embedding=np.ones(512, dtype=np.float32))
        self.sharp = np.repeat(((np.indices((112, 112)).sum(axis=0)//8 % 2)*100+70)
                               .astype(np.uint8)[:, :, None], 3, axis=2)
        self.blur = cv2.GaussianBlur(self.sharp, (31, 31), 8)
        for name, value in [('MIN_LIGHT', 40), ('MAX_LIGHT', 220), ('MIN_SHARPNESS', 35)]:
            p = patch.object(core, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_shared_capacity_cancel_and_recovery(self):
        entered, release = Event(), Event()

        def blocked(_):
            entered.set()
            return release.wait(5)

        async def check():
            task = asyncio.create_task(core._infer(blocked, None))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 3))
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                for path, payload in [
                    ("process-frame", {"json": {"image_base64": "AAAA"}}),
                    ("register-face", {"files": {"file": ("test.jpg", b"test")}}),
                ]:
                    response = self.client.post("/api/v1/" + path, **payload)
                    self.assertEqual(response.status_code, 503)
                    self.assertEqual(response.headers["Retry-After"], "1")
                    with patch.object(ai_core_client.httpx, "post", return_value=response):
                        with self.assertRaises(ai_core_client.InferenceBusy):
                            ai_core_client.process_frame("AAAA")
                        with self.assertRaises(ai_core_client.InferenceBusy):
                            ai_core_client.register_face(b"test")
            finally:
                release.set()
                # Drain the same worker before testing admission again.
                await asyncio.wrap_future(core._worker.submit(lambda: None))
            with self.assertRaises(ZeroDivisionError):
                await core._infer(lambda x: 1/x, 0)
            self.assertEqual(await core._infer(abs, -1), 1)

        with patch.object(core, "_slots", BoundedSemaphore(1)):
            asyncio.run(check())

    def test_registration(self):
        with patch.object(core, "app_ai") as model:
            model.get.return_value = [self.face]
            for img, code in [(self.blur, "anh_mo"), (self.sharp, None),
                              (self.sharp//10, "anh_loi"), (self.sharp//10+230, "anh_loi")]:
                raw = cv2.imencode(".png", img)[1].tobytes()
                result = self.client.post("/api/v1/register-face", files={"file": raw})
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json().get("error_code"), code)
                with patch.object(ai_core_client.httpx, "post", return_value=result):
                    parsed = ai_core_client.register_face(raw)
                self.assertEqual(len(parsed["vector"]), 0 if code else 512)
                self.assertEqual(parsed.get("error_code"), code)

    def test_optional_passive_score_round_trip(self):
        image = base64.b64encode(cv2.imencode(".png", self.sharp)[1]).decode()
        with patch.object(core, "app_ai") as model, \
             patch.object(core.passive, "real_score", return_value=.82) as score, \
             patch.object(ai_core_client.httpx, "post",
                          side_effect=lambda url, json, timeout: self.client.post("/api/v1/process-frame", json=json)):
            model.get.return_value = [self.face]
            self.assertIsNone(ai_core_client.process_frame(image)[0]["pad_real"])
            score.assert_not_called()
            self.assertEqual(ai_core_client.process_frame(image, check_passive=True)[0]["pad_real"], .82)
            score.side_effect = FileNotFoundError()
            with self.assertLogs(level="ERROR"), self.assertRaises(RuntimeError):
                ai_core_client.process_frame(image, check_passive=True)

    def test_mixed_frame(self):
        second = SimpleNamespace(**vars(self.face))
        second.bbox = np.array([112, 0, 230, 112])
        second.kps = np.array([[140, 40], [180, 40], [170, 60], [150, 80], [175, 80]])
        raw = cv2.imencode(".png", np.hstack([self.blur, self.sharp]))[1]
        image = base64.b64encode(raw).decode()
        with patch.object(core, "app_ai") as model:
            model.get.return_value = [self.face, second]
            response = self.client.post("/api/v1/process-frame", json={"image_base64": image})
        self.assertEqual(response.json()["face_count"], 2)
        self.assertNotIn("embedding", response.json()["faces"][0])
        with patch.object(ai_core_client.httpx, "post", return_value=response):
            bad, good = ai_core_client.process_frame(image)
        self.assertNotIn("vector", bad)
        self.assertEqual(bad["error_code"], "anh_mo")
        self.assertEqual(len(good["vector"]), 512)
        self.assertAlmostEqual(good["nose_offset"], .25)

    def test_invalid_box_and_empty_file(self):
        self.assertEqual(core.quality_error(self.sharp, [-10, 2, -1, 50])[0], "anh_loi")
        res = self.client.post("/api/v1/register-face", files={"file": ("empty.png", b"")})
        self.assertEqual(res.status_code, 400)
