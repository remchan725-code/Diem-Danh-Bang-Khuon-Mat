"""Enrollment quality checks without model downloads or personal photos."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import numpy as np

path = Path(__file__).resolve().parents[1] / "FaceID-Administration" / "face_engine.py"
spec = importlib.util.spec_from_file_location("web_engine", path)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


class WebFaceQuality(unittest.TestCase):
    def setUp(self):
        self.image = np.random.default_rng(7).integers(0, 256, (640, 640, 3), dtype=np.uint8)
        self.box = np.array([160., 120., 320., 400.])
        self.points = np.full((5, 2), 320.)

    def test_retry_needs_same_box_and_high_confidence(self):
        for left, score, accepted in [(268., .91, True), (268., .89, False), (10., .99, False)]:
            results = [(self.box, self.points, .82),
                       (np.array([left, 256., 104., 128.]), self.points, score)]
            with patch.object(engine, "locate", side_effect=results):
                if accepted:
                    points, actual = engine.detect(self.image, None)
                    np.testing.assert_allclose(points, self.points)
                    self.assertEqual(actual, score)
                else:
                    with self.assertRaises(engine.PhotoError):
                        engine.detect(self.image, None)

    def test_bad_quality_never_retried(self):
        for value, reason in [(0, "ánh sáng"), (128, "mờ"), (255, "ánh sáng")]:
            with patch.object(engine, "locate", return_value=(self.box, self.points, .88)) as locate:
                with self.assertRaisesRegex(engine.PhotoError, reason):
                    engine.detect(np.full_like(self.image, value), None)
                locate.assert_called_once()

    def test_landscape_retry_preserves_full_frame_coordinates(self):
        detector = Mock()
        detector.get_inputs.return_value = [Mock()]
        outputs = [np.zeros((12800, 1)), np.zeros(1), np.zeros(1),
                   np.full((12800, 4), 10.), None, None, np.zeros((12800, 10))]
        scores = outputs[0].copy()
        scores[2*(40*80+40)] = .96
        detector.run.side_effect = [outputs, [scores, *outputs[1:]]]
        wide = np.zeros((720, 1280, 3), dtype=np.uint8)
        box, points, score = engine.locate(wide, detector)
        np.testing.assert_allclose(box, [480, 200, 320, 320])
        np.testing.assert_allclose(points[0], [640, 360])
        self.assertEqual(score, .96)

    def test_distinct_face_not_merged_with_nested_detection(self):
        detector = Mock()
        detector.get_inputs.return_value = [Mock()]
        idx = 2*(40*80+40)
        scores = np.zeros((12800, 1))
        scores[idx:idx+2, 0] = [.96, .78]
        boxes = np.full((12800, 4), 10.)
        boxes[idx+1] = 5.
        points = np.zeros((12800, 10))
        points[idx:idx+2] = [-2,-2,2,-2,0,0,-2,2,2,2]
        detector.run.return_value = [scores, np.zeros(1), np.zeros(1), boxes, None, None, points]
        self.assertEqual(engine.locate(self.image, detector)[2], .96)
        points[idx+1] += 2
        with self.assertRaisesRegex(engine.PhotoError, "nhiều"):
            engine.locate(self.image, detector)

    def test_wide_webcam_confidence_retry_keeps_threshold(self):
        for score in (.88, .91):
            results = [(self.box, self.points, .82),
                       (np.array([268., 256., 104., 128.]), self.points, score)]
            with patch.object(engine, "locate", side_effect=results):
                wide = np.tile(self.image, (1, 2, 1))
                if score < .9:
                    with self.assertRaises(engine.PhotoError):
                        engine.detect(wide, None)
                else:
                    self.assertEqual(engine.detect(wide, None)[1], score)

    def test_face_count_never_retried(self):
        for count, reason in [(0, "Không tìm thấy"), (2, "nhiều")]:
            detector = Mock()
            detector.get_inputs.return_value = [Mock()]
            scores = np.zeros((100, 1))
            scores[[10, 90][:count]] = .99
            detector.run.return_value = [scores, np.zeros(1), np.zeros(1),
                                         np.ones((100, 4)), None, None, np.zeros((100, 10))]
            with self.assertRaisesRegex(engine.PhotoError, reason):
                engine.detect(self.image, detector)
            detector.run.assert_called_once()
