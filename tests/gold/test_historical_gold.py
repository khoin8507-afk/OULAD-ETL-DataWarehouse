"""Code-only archive integrity; all tampering uses isolated synthetic copies."""
from pathlib import Path
import tempfile,unittest
import hashlib,json,platform,zipfile
from src.gold.acceptance import processing_identity,processing_files
from scripts.verify_historical_gold_source import verify
from src.gold.sources import GoldSourceError
ROOT=Path(__file__).resolve().parents[2];BASE=ROOT/'historical/gold-671b060f';VERSION='671b060fe3eeb10974e110313d94a4fdc9f8971f0ee9899043e539be7f3ca7c2'
class HistoricalGoldTests(unittest.TestCase):
    def test_archived_producer_requires_its_recorded_runtime(self):
        manifest=BASE/'source-manifest.json';before=manifest.read_bytes()
        recorded=json.loads(before)['processing']['runtime']
        current=dict(python=platform.python_version(),implementation=platform.python_implementation(),system=platform.system(),machine=platform.machine())
        with tempfile.TemporaryDirectory() as t:
            if current==recorded:
                self.assertEqual(verify(BASE/'source.zip',manifest,VERSION,Path(t)/'source')['assets'],71)
            else:
                # The Windows producer must not be certified by a Linux interpreter.
                with self.assertRaisesRegex(GoldSourceError,'^Historical Gold processing/dependency/runtime differs$'):
                    verify(BASE/'source.zip',manifest,VERSION,Path(t)/'source')
        self.assertEqual(manifest.read_bytes(),before)
    def test_synthetic_current_runtime_archive_recomputes_fingerprint(self):
        with tempfile.TemporaryDirectory() as t:
            work=Path(t);source=work/'synthetic-source';source.mkdir()
            for name in processing_files(ROOT):
                target=source/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((ROOT/name).read_bytes())
            spec=processing_identity(source);archive=work/'synthetic.zip'
            with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
                for name in sorted(spec['files']):z.write(source/name,name)
            manifest=work/'synthetic-manifest.json'
            manifest.write_text(json.dumps(dict(contract='oulad-gold-source-archive-v1',archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),processing=spec)),encoding='utf-8')
            result=verify(archive,manifest,spec['fingerprint'],work/'verified')
            self.assertEqual(result['fingerprint'],spec['fingerprint'])
            self.assertEqual(result['assets'],len(spec['files']))
            self.assertFalse(result['archived_code_executed'])
    def test_corrupted_archive_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'source.zip';p.write_bytes((BASE/'source.zip').read_bytes()+b'synthetic corruption')
            with self.assertRaises(GoldSourceError):verify(p,BASE/'source-manifest.json',VERSION,Path(t)/'source')
    def test_wrong_trusted_fingerprint_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(GoldSourceError):verify(BASE/'source.zip',BASE/'source-manifest.json','0'*64,Path(t)/'source')
