import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "FaceID-Backend"))
from liveness import HeadChallenge


@patch("liveness.secrets.choice", return_value=-1)
class ChallengeTests(unittest.TestCase):
    def test_timeout_identity_round_and_invalid_pose(self, choice):
        for key, student, offset, t in [
            (1, 5, .3, 22), (2, 5, .3, 3), (1, 6, .3, 3),
            (1, 5, None, 3), (1, 5, float("nan"), 3)
        ]:
            check = HeadChallenge().check
            with patch("liveness.monotonic", side_effect=[0, 1, t, t+1]):
                self.assertIn("trái", check(1, 5, 0, "a"))
                self.assertIn("phải", check(1, 5, -.3, "b"))
                self.assertTrue(check(key, student, offset, "c"))
                self.assertIn("trái", check(key, student, 0, "d"))

    def test_minimum_delay_and_single_use(self, choice):
        check = HeadChallenge().check
        with patch("liveness.monotonic", side_effect=[0, .1, 1, 2, 3, 4]):
            self.assertIn("trái", check(1, 5, 0, "a"))
            self.assertIn("trái", check(1, 5, -.3, "b"))
            self.assertIn("phải", check(1, 5, -.3, "c"))
            self.assertTrue(check(1, 5, .3, "d"))
            self.assertIsNone(check(1, 5, 0, "e"))
            self.assertTrue(check(1, 5, 0, "f"))
