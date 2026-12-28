import base64
import unittest
from unittest.mock import patch

import numpy as np

from tools import liveness_lab as lab


class LabTests(unittest.TestCase):
    def setUp(self):
        self.vector = np.eye(1, 512)[0]
        self.trial = lab.Trial(self.vector)

    def scan(self, t, offset=0, raw=b"a", faces=None):
        if faces is None:
            faces = [{"embedding": self.vector, "nose_offset": offset}]
        with patch.object(lab, "analyze", return_value=faces), \
             patch.object(lab, "monotonic", side_effect=[t, t+.1]), \
             patch("liveness.monotonic", return_value=t), \
             patch("liveness.secrets.choice", return_value=1):
            return self.trial.scan(1, base64.b64encode(raw))

    def test_trial_and_minimal_report(self):
        for i, offset in enumerate([0, .3, -.3, 0]):
            self.scan(i*2, offset, bytes([i]))
        row = self.trial.report("live", "DroidCam", "normal")
        self.assertEqual(row["outcome"], "passed")
        self.assertEqual(row["median_ai_ms"], 100)
        self.assertEqual(row["duration_s"], 6.1)
        self.assertEqual(set(row), {"kind", "device", "light", "outcome", "threshold",
                                    "frames", "duration_s", "median_ai_ms"})

    def test_timeout_categories(self):
        for faces, expected in [([], "capture_error"),
                                ([{"embedding": self.vector}], "missing_pose"),
                                ([{"embedding": -self.vector}], "mismatch"),
                                (None, "incomplete")]:
            self.trial = lab.Trial(self.vector)
            self.scan(0, faces=faces)
            self.scan(21)
            self.assertEqual(self.trial.outcome, expected)

    def test_group_denominators(self):
        rows = [dict(kind=k, device="DroidCam", light="dim", threshold=.4, outcome=o)
                for k, o in [("live", "passed"), ("live", "capture_error"), ("print", "passed")]]
        live, attack = lab.summary(rows)
        self.assertIn("errors=1/2", live)
        self.assertIn("errors=1/1", attack)

    @patch.dict("os.environ", FACE_PAD_THRESHOLD="0.5")
    def test_hybrid_requires_both_checks(self):
        for mode in ("passive", "hybrid"):
            self.trial = lab.Trial(self.vector, mode)
            for t, score in [(0, .1), (2, .9)]:
                self.scan(t, faces=[dict(embedding=self.vector, pad_real=score, nose_offset=0)])
                if t == 0:
                    self.assertFalse(self.trial.challenge.pending)
                    self.assertIsNone(self.trial.outcome)
            self.assertEqual(self.trial.outcome, "passed" if mode == "passive" else None)
            self.assertEqual(self.trial.scores, [.1, .9])
