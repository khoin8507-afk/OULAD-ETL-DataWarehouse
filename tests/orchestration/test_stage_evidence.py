"""Independent synthetic bytes/lineage probes; fake clients expose GET only."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
from scripts import orchestration_stage as stage


class Client:
    def __init__(self, raw): self.raw = raw; self.reads = []
    def get_object(self, **kw):
        self.reads.append(kw['Key'])
        return {'Body': io.BytesIO(self.raw), 'ETag': '"synthetic"'}
    def close(self): pass


class StageEvidenceTests(unittest.TestCase):
    def test_production_observation_pins_bytes_etag_and_value(self):
        raw = b'{"synthetic":"pointer"}'
        client = Client(raw); cfg = types.SimpleNamespace(bucket='synthetic')
        fake = types.SimpleNamespace(load_gold=lambda *args: (cfg, client))
        with patch.object(stage, 'clients', return_value=(cfg, client)), patch.dict(sys.modules, {'src.gold.storage': fake}):
            result = stage.observe({'gold_runtime': 'not-read'})
        self.assertEqual(set(result), {'bronze', 'silver', 'gold'})
        self.assertEqual(result['gold'], [json.loads(raw), '"synthetic"', hashlib.sha256(raw).hexdigest()])
        self.assertEqual(client.reads, ['published/bronze.json', 'published/silver.json', 'published/gold.json'])

    def test_changed_object_bytes_fail_checksum(self):
        client = Client(b'changed')
        m = {'tables': {'synthetic': {'parquet_key': 'isolated/file', 'parquet_bytes': 7, 'parquet_sha256': 'a'*64}}}
        with self.assertRaisesRegex(ValueError, 'checksum'):
            stage.verify_objects(client, types.SimpleNamespace(bucket='synthetic'), m)

    def test_record_tamper_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'synthetic.json'; p.write_bytes(b'{}')
            with self.assertRaises(ValueError): stage.read_pinned(p, 'a'*64)

    def test_all_gold_files_verified_and_corruption_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); (root/'parquet').mkdir(); tables = {}
            for i in range(14):
                name = 'synthetic' + str(i); p = root/'parquet'/(name+'.parquet')
                p.write_bytes(b'SYNTHETIC_BYTES_NOT_PARQUET')
                tables[name] = {'file': 'parquet/'+name+'.parquet', 'bytes': p.stat().st_size, 'sha256': stage.digest(p)}
            (root/'acceptance.json').write_text(json.dumps({'parquet': tables}))
            stage.verify_gold_parquet({'workspace': str(root)})
            (root/'parquet/synthetic0.parquet').write_bytes(b'changed')
            with self.assertRaises(ValueError): stage.verify_gold_parquet({'workspace': str(root)})

    def test_incomplete_gold_inventory_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); (root/'acceptance.json').write_text('{"parquet":{}}')
            with self.assertRaises(ValueError): stage.verify_gold_parquet({'workspace': str(root)})


if __name__ == '__main__': unittest.main()
