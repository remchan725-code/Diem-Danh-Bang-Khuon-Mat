import csv
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter
import unittest
from unittest.mock import Mock, patch

import qa_attendance_load as qa


class GpuMonitorTests(unittest.TestCase):
    def test_rate_limit(self):
        self.assertEqual([qa.paced_rate(4, t) for t in (71, 72, 74, 76)], [4, 2, 1, .5])
        self.assertEqual(qa.paced_rate(1, 72), 1)
        with self.assertRaises(RuntimeError):
            qa.paced_rate(4, 78)

    def test_stops_at_limit_and_keeps_last_sample(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(qa.fixture, "ROOT", Path(tmp)), \
             patch.dict("sys.modules", psutil=Mock()), \
             patch.object(qa.subprocess, "check_output", side_effect=[
                 "77, 1200, 40, 0, 1500", "78, 1300, 52, 0, 1400"]) as read:
            lab = Path(tmp) / "face-lab"
            lab.mkdir()
            stop = Mock()
            stop.is_set.return_value = False
            process = Mock()
            process.memory_info.return_value.rss = 1024
            with self.assertRaisesRegex(RuntimeError, "78 C"):
                qa.gpu_samples(stop, process, perf_counter(), lambda: 8, 4, Mock())
            self.assertEqual(read.call_count, 2)
            with next(lab.glob("gpu-*.csv")).open() as f:
                self.assertEqual([r["temp_c"] for r in csv.DictReader(f)], ["77", "78"])

    def test_missing_temperature_is_an_error(self):
        with patch.object(qa.subprocess, "check_output", return_value="N/A, 1000, 20, 0, 1500"):
            with self.assertRaises(ValueError):
                qa.gpu_status()
        with patch.object(qa.subprocess, "check_output", side_effect=subprocess.TimeoutExpired("gpu", 2)):
            with self.assertRaises(subprocess.TimeoutExpired):
                qa.gpu_status()
