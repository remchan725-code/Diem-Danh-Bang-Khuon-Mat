import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "FaceID-Backend"))
from ai_service import passive
from liveness import passes_pad, pad_threshold


class PassiveTests(unittest.TestCase):
    def test_rgb_crop_and_class_zero(self):
        img = np.zeros((8, 8, 3), dtype=np.uint8)
        img[2:6, 1:5] = [10, 20, 30]
        with patch.object(passive, "session") as session:
            session.return_value.run.return_value = [np.array([[.7, .3]])]
            self.assertEqual(passive.real_score(img, [1, 2, 5, 6]), .7)
            tensor = session.return_value.run.call_args.args[1]["actual_input_1"]
            self.assertEqual(tensor.shape, (1, 3, 128, 128))
            self.assertEqual(tensor.dtype, np.float32)
            np.testing.assert_allclose(tensor[0, :, 0, 0],
                                       ([30, 20, 10] - passive.MEAN) / passive.SCALE)

    def test_invalid_output(self):
        with patch.object(passive, "session") as session:
            for scores in [[.9, .9], [float("nan"), .5], [1.1, -.1], [.8]]:
                session.return_value.run.return_value = [np.array([scores])]
                with self.assertRaises(ValueError):
                    passive.real_score(np.zeros((4, 4, 3), np.uint8), [0, 0, 4, 4])

    def test_invalid_model(self):
        with patch.object(Path, "read_bytes", return_value=b"wrong"):
            with self.assertRaisesRegex(ValueError, "checksum"):
                passive.session.__wrapped__()

    def test_threshold_and_missing_scores(self):
        for value in [None, False, "0.6", float("nan"), 1.01, -1]:
            with self.assertRaises(RuntimeError):
                passes_pad(value, .5)
        self.assertTrue(passes_pad(.5, .5))
        self.assertFalse(passes_pad(.49, .5))
        with patch.dict("os.environ", FACE_PAD_THRESHOLD="nan"):
            with self.assertRaises(ValueError):
                pad_threshold()
