import unittest
from tools.face_benchmark import calibrate, summarize


def trial(i, same, distance):
    return dict(trial_id=str(i), reference_id="A", probe_id="A" if same else "B",
                reference_session="1", session="2", split="evaluation",
                latency_ms=i, cosine_distance=distance, status="scored")


class BenchmarkTests(unittest.TestCase):
    def test_calibrate_excludes_evaluation_and_handles_ties(self):
        rows = [dict(trial(i, same, score), split="calibration")
                for i, same, score in [(1, True, .2), (2, True, .3), (3, False, .3), (4, False, .9)]]
        rows.extend([dict(trial(5, True, .6), reference_id="C", probe_id="C"),
                     dict(trial(6, False, .1), reference_id="C", probe_id="D")])
        report = calibrate(rows, [0, .5])
        self.assertNotIn("evaluation", report)
        self.assertEqual([p["calibration"]["threshold"] for p in report["candidates"]], [.2, .3])
        self.assertTrue(report["candidates"][0]["below_one_error_step"])
        locked = calibrate(rows, [0])
        self.assertFalse(locked["evaluation_far_within_target"])
        self.assertEqual(locked["evaluation"]["FRR"], 1)

    def test_no_valid_threshold_or_missing_labels(self):
        rows = [dict(trial(1, True, .3), split="calibration"),
                dict(trial(2, False, .2), split="calibration")]
        self.assertIsNone(calibrate(rows, [.01])["candidates"][0]["calibration"])
        for data, target in [(rows[:1], .1), (rows, -1), (rows, float("nan"))]:
            with self.assertRaises(ValueError):
                calibrate(data, [target])

    def test_boundary_and_denominators(self):
        rows = [trial(1, True, .4), trial(2, True, .41),
                trial(3, False, .2), trial(4, False, .6), trial(5, False, .7)]
        rows.append(dict(trial(6, True, ""), status="anh_mo"))
        result = summarize(rows, .4)["splits"]["evaluation"]
        self.assertEqual(result["FAR"], 1/3)
        self.assertEqual(result["FRR"], 2/3)
        self.assertEqual(result["unscored"], {"anh_mo": 1})
        self.assertEqual(result["latency_p95_ms"], 6)
        self.assertIsNone(summarize(rows[:1], .4)["splits"]["evaluation"]["FAR"])

    def test_reject_invalid_or_leaked_trials(self):
        row = trial(1, True, .3)
        for rows in ([], [row, row], [dict(row, session="1")], [dict(row, cosine_distance="nan")],
                     [row, dict(trial(2, False, .7), split="calibration")]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                summarize(rows, .4)
