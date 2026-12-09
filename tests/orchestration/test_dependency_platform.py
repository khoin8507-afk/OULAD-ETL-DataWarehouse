from pathlib import Path
import unittest
from src.orchestration.dependencies import verify_dependencies,entries
ROOT=Path(__file__).resolve().parents[2]
class PlatformTests(unittest.TestCase):
 def test_linux_exact_delta(self):
  values=entries(ROOT/'orchestration/linux-locks/prefect.lock')
  self.assertEqual(verify_dependencies(ROOT,'Linux',values.__getitem__),105)
 def test_windows_original_preserved(self):
  values=entries(ROOT/'orchestration/requirements.lock')
  self.assertEqual(verify_dependencies(ROOT,'Windows',values.__getitem__),106)
 def test_wrong_version_refused(self):
  with self.assertRaises(ValueError):verify_dependencies(ROOT,'Linux',lambda n:'incorrect')
 def test_unverified_platform_refused(self):
  with self.assertRaises(ValueError):verify_dependencies(ROOT,'Darwin')
