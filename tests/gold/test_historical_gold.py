"""Code-only archive integrity; all tampering uses isolated synthetic copies."""
from pathlib import Path
import tempfile,unittest
from scripts.verify_historical_gold_source import verify
from src.gold.sources import GoldSourceError
ROOT=Path(__file__).resolve().parents[2];BASE=ROOT/'historical/gold-671b060f';VERSION='671b060fe3eeb10974e110313d94a4fdc9f8971f0ee9899043e539be7f3ca7c2'
class HistoricalGoldTests(unittest.TestCase):
    def test_archived_producer_recomputes_exact_fingerprint(self):
        with tempfile.TemporaryDirectory() as t:self.assertEqual(verify(BASE/'source.zip',BASE/'source-manifest.json',VERSION,Path(t)/'source')['assets'],71)
    def test_corrupted_archive_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'source.zip';p.write_bytes((BASE/'source.zip').read_bytes()+b'synthetic corruption')
            with self.assertRaises(GoldSourceError):verify(p,BASE/'source-manifest.json',VERSION,Path(t)/'source')
    def test_wrong_trusted_fingerprint_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(GoldSourceError):verify(BASE/'source.zip',BASE/'source-manifest.json','0'*64,Path(t)/'source')
