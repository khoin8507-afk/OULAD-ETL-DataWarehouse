"""Frozen archive integrity; all tampering uses isolated copies, never live data."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import os
import tempfile
import unittest
from uuid import uuid4
import zipfile

from scripts.verify_historical_source import verify

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'historical/silver-2c46cbc5'
VERSION='2c46cbc58e6239ac410ece374ca49a5ca21a435ed352b4ebe25b7310687471fd'


class HistoricalSourceTest(unittest.TestCase):
    def setUp(self):
        self.temp=Path(tempfile.gettempdir())/('oulad-source-test-'+uuid4().hex);self.temp.mkdir();self.addCleanup(shutil.rmtree,self.temp)
        self.archive=self.temp/'source.zip';self.manifest=self.temp/'source-manifest.json'
        shutil.copyfile(BASE/'source.zip',self.archive);shutil.copyfile(BASE/'source-manifest.json',self.manifest)

    def test_frozen_twenty_assets(self):
        self.assertEqual(verify(self.archive,self.manifest,VERSION)['assets'],20)

    def test_corrupt_archive_is_rejected(self):
        self.archive.write_bytes(self.archive.read_bytes()+b'corrupted')
        with self.assertRaises(ValueError):verify(self.archive,self.manifest,VERSION)

    def test_wrong_trusted_fingerprint_is_rejected(self):
        with self.assertRaises(ValueError):verify(self.archive,self.manifest,'0'*64)

    def test_extra_private_member_even_with_updated_zip_hash_is_rejected(self):
        with zipfile.ZipFile(self.archive,'a') as z:z.writestr('.env','SYNTHETIC_NOT_A_SECRET=fixture')
        m=json.loads(self.manifest.read_text());m['archive_sha256']=hashlib.sha256(self.archive.read_bytes()).hexdigest();self.manifest.write_text(json.dumps(m))
        with self.assertRaises(ValueError):verify(self.archive,self.manifest,VERSION)

    def test_changed_asset_inventory_is_rejected(self):
        m=json.loads(self.manifest.read_text());m['assets'][0]['sha256']='0'*64;self.manifest.write_text(json.dumps(m))
        with self.assertRaises(ValueError):verify(self.archive,self.manifest,VERSION)

    def test_private_identity_metadata_is_absent(self):
        with zipfile.ZipFile(self.archive) as z:identity=json.loads(z.read('processing-identity.json'))
        self.assertFalse(set(identity)&{'key_binding','key_registry_reference','key_version','input_manifest_sha256','input_dataset_version'})

    def test_archived_versioning_code_recomputes_fingerprint(self):
        verify(self.archive,self.manifest,VERSION)
        with zipfile.ZipFile(self.archive) as z:z.extractall(self.temp/'extracted')
        env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'};env.pop('PYTHONPATH',None)
        code="import json;from pathlib import Path;from src.transform.versioning import code_version;print(code_version(json.loads(Path('../processing-identity.json').read_text(encoding='utf-8'))))"
        result=subprocess.run([sys.executable,'-B','-c',code],cwd=self.temp/'extracted/source',env=env,capture_output=True,text=True)
        self.assertEqual(result.returncode,0);self.assertEqual(result.stdout.strip(),VERSION)


if __name__=='__main__':unittest.main()
