import csv
import io
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication
from tools.capture_faces import Capture, save_frame
from tools.face_benchmark import calibrate
from tools.face_trials import FIELDS, generate, load_manifest


def config(person, role="reference", session="S1", split="calibration"):
    return SimpleNamespace(subject=person, session=session, split=split,
                           role=role, device="mock", conditions="test")


class TrialTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.manifest = self.root / "manifest.csv"

    def test_manual_capture_only(self):
        app = QApplication.instance() or QApplication([])
        camera = Mock()
        camera.read.return_value = (True, np.full((80, 80, 3), 70, np.uint8))
        window = Capture(camera, config("A"), self.root)
        window.tick()
        self.assertFalse(self.manifest.exists())
        window.button.click()
        self.assertEqual(len(load_manifest(self.manifest)), 1)
        window.close()
        camera.release.assert_called_once()
        app.processEvents()

    def test_capture_to_calibration(self):
        for subject, value in [("A", 30), ("B", 180)]:
            for role, session, offset in [("reference", "S1", 0), ("probe", "S2", 5)]:
                save_frame(self.root, config(subject, role, session),
                           np.full((32, 32, 3), value + offset, np.uint8))
        model = Mock()
        model.get.side_effect = lambda img: [SimpleNamespace(
            bbox=[0, 0, 32, 32], det_score=.95,
            embedding=[1, 0] if img.mean() < 100 else [0, 1])]
        records = load_manifest(self.manifest)
        output = generate(records, model, lambda *_: None)
        self.assertEqual(len(output), 4)
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(FIELDS)
        writer.writerows(output)
        stream.seek(0)
        report = calibrate(csv.DictReader(stream), [.01])
        self.assertEqual(report["baseline_calibration"]["impostor"], 2)
        self.assertEqual(report["baseline_calibration"]["genuine"], 2)
        self.assertEqual(report["baseline_calibration"]["FAR"], 0)
        self.assertEqual(report["baseline_calibration"]["FRR"], 0)

    def test_capture_guards(self):
        image = np.zeros((32, 32, 3), np.uint8)
        path = save_frame(self.root, config("A"), image)
        for args in (config("A", "probe"), config("A", split="evaluation"), config("B")):
            with self.assertRaises(ValueError):
                save_frame(self.root, args, image)
        path.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            load_manifest(self.manifest)
