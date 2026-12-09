import unittest
from pathlib import Path
from src.transform.linux_profile import validate_linux_sets
class LinuxProfile(unittest.TestCase):
    def locked(self):
        f=Path(__file__).resolve().parents[2]/'orchestration/linux-locks/silver.lock'
        return {n.lower().replace('_','-'):v for n,v in (s.split('==') for s in f.read_text().splitlines() if s and not s.startswith('#'))}
    def test_installed43_active41(self):
        d=self.locked();validate_linux_sets(d,{k:v for k,v in d.items() if k not in ('colorama','tzdata')},d,d)
    def test_extra_distribution_refused(self):
        d=self.locked()
        with self.assertRaises(ValueError):validate_linux_sets(d,{k:v for k,v in d.items() if k not in ('colorama','tzdata')},d,{**d,'unexpected':'1'})
    def test_inactive_version_must_match(self):
        d=self.locked()
        with self.assertRaises(ValueError):validate_linux_sets(d,{k:v for k,v in d.items() if k not in ('colorama','tzdata')},d,{**d,'tzdata':'wrong'})
if __name__=='__main__':unittest.main()
