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

    def test_summarize_trial_verdicts_and_vietnamese_error_reasons(self):
        live_ok = pad.summarize_trial(trial("live", [.91, .95]), threshold=.5, avg_ms=22.4)
        self.assertTrue(live_ok["ok"])
        self.assertEqual(live_ok["tone"], "ok")
        self.assertIn("ĐẠT", live_ok["text"])
        self.assertIn("TB 22 ms/khung", live_ok["text"])

        live_bad = pad.summarize_trial(
            dict(session="b", device="Web Camera", model="anti-spoof-mn3", light="dim",
                 kind="live", samples=[dict(score=.02)] + [dict(error="anh_loi")] * (pad.N - 1)),
            threshold=.5,
        )
        self.assertFalse(live_bad["ok"])
        self.assertEqual(live_bad["tone"], "fail")
        self.assertIn("BỊ CHẶN NHẦM", live_bad["text"])
        self.assertIn("thiếu/quá sáng", live_bad["text"])

        screen_blocked = pad.summarize_trial(trial("screen", [.01, .03]), threshold=.5)
        self.assertTrue(screen_blocked["ok"])
        self.assertIn("CHẶN ĐƯỢC GIẢ MẠO", screen_blocked["text"])

        screen_leaked = pad.summarize_trial(trial("screen", [.01, .62]), threshold=.5)
        self.assertFalse(screen_leaked["ok"])
        self.assertIn("BỊ LỌT QUA", screen_leaked["text"])

        no_score = pad.summarize_trial(trial("print", []), threshold=.5)
        self.assertIsNone(no_score["ok"])
        self.assertEqual(no_score["tone"], "warn")
        self.assertIn("CHƯA CHẤM ĐƯỢC ĐIỂM", no_score["text"])

    def test_format_report_text_shows_readable_groups_and_missing_warning(self):
        rows = [
            trial("live", [.92, .95], session="s1"),
            trial("screen", [.02, .04], session="s2"),
        ]
        text = pad.format_report_text(rows, threshold=.5)
        self.assertIn("Người thật: Qua 1/1 lượt (chặn nhầm 0)", text)
        self.assertIn("Ảnh màn hình: Chặn được 1/1 lượt (lọt qua 0)", text)
        self.assertIn("Ảnh in", text)
        self.assertIn("Video phát lại", text)
