"""Synthetic subprocesses only; all output stays in a test-owned folder."""
from pathlib import Path
import os
import sys
import tempfile
import time
import unittest
from src.orchestration.supervision import supervise, StageFailure, single_run


class SupervisionTests(unittest.TestCase):
    def test_success_and_sanitized_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            result = supervise([sys.executable, '-c', 'print("synthetic")'], root,
                               timeout=10, budget_bytes=1024**2, minimum_free_bytes=0)
            self.assertEqual(result['status'], 'PASS')
            with self.assertRaisesRegex(StageFailure, '^Stage process failed$'):
                supervise([sys.executable, '-c', 'raise SystemExit(2)'], root,
                          timeout=10, budget_bytes=1024**2, minimum_free_bytes=0)

    def test_timeout_is_bounded(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(StageFailure, 'timeout'):
                supervise([sys.executable, '-c', 'import time; time.sleep(30)'], Path(folder),
                          timeout=.5, budget_bytes=1024**2, minimum_free_bytes=0)

    def test_disk_budget_rejected_before_launch(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'synthetic').write_bytes(b'xx')
            with self.assertRaisesRegex(StageFailure, 'budget'):
                supervise([sys.executable, '-c', 'raise SystemExit(0)'], root,
                          timeout=10, budget_bytes=1, minimum_free_bytes=0)

    def test_concurrent_runs_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'run.lock'
            with single_run(path):
                with self.assertRaises((OSError, StageFailure)):
                    with single_run(path):
                        self.fail('Concurrent run acquired lock')

    def test_invalid_limits_fail_closed(self):
        with self.assertRaises(ValueError):
            supervise([sys.executable], Path('.'), timeout=0, budget_bytes=1)

    def test_timeout_kills_descendant_before_late_write(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); marker = root / 'late-marker'
            child = 'import time; from pathlib import Path; time.sleep(1.5); Path(' + repr(str(marker)) + ').write_text("synthetic")'
            parent = 'import subprocess,sys,time; subprocess.Popen([sys.executable,"-c",' + repr(child) + ']); time.sleep(30)'
            with self.assertRaisesRegex(StageFailure, 'timeout'):
                supervise([sys.executable, '-c', parent], root, timeout=.5,
                          budget_bytes=1024**2, minimum_free_bytes=0)
            time.sleep(1.6)
            self.assertFalse(marker.exists())


if __name__ == '__main__':
    unittest.main()
