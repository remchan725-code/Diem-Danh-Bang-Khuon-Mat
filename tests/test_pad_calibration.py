import unittest
from unittest.mock import patch

from tools import pad_calibration as pad


def trial(kind, scores, session="a"):
    return dict(session=session, device="DroidCam", model="anti-spoof-mn3", light="normal",
                kind=kind, samples=[dict(score=s) for s in scores] +
                [dict(error="no_face")] * (pad.N - len(scores)))


class PadCalibrationTests(unittest.TestCase):
    def test_equal_boundary_and_retry(self):
        rows = [trial(kind, [.1, .5]) for kind in ("live", "screen")]
        live, attack = pad.compare(rows, [.5])
        self.assertEqual(live["trial_errors"], 0)
        self.assertEqual(attack["trial_errors"], 1)
        self.assertEqual(attack["frame_error_rate"], .5)
        self.assertEqual(attack["excluded_frames"], 6)

    def test_no_score_not_a_successful_block(self):
        row, = pad.compare([trial("print", [])], [.5])
        self.assertEqual(row["excluded_trials"], 1)
        self.assertIsNone(row["trial_error_rate"])
        self.assertIsNone(row["frame_error_rate"])

    def test_sessions_and_attack_types_separate(self):
        rows = [trial("screen", [.1]), trial("screen", [.8], "b"), trial("replay", [.9])]
        self.assertEqual(len(list(pad.compare(rows, [.5]))), 3)

    def test_invalid_scores(self):
        with self.assertRaises(RuntimeError):
            list(pad.compare([trial("live", [float("nan")])]))

    def test_measure_without_storing_face(self):
        face = {"embedding": [1], "pad_real": .23, "nose_offset": -.12}
        with patch.object(pad.lab, "analyze", return_value=[face]):
            self.assertEqual(pad.measure(1, "frame"), {"score": .23, "offset": -.12})
