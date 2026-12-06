import contextlib
import io
import hashlib
import threading
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import duckdb
from botocore.exceptions import ClientError

from scripts.profile_oulad import SCHEMA, checksum, snapshot
from src.extract.bronze import run_bronze
from src.extract.oulad import convert_table, verify_table
from src.load.storage import StorageConfig


class MemoryS3:
    """Atomic conditional PUT with content ETags, shared by pipeline regression tests."""
    def __init__(self):
        self.objects = {}
        self.metadata = {}
        self.lock = threading.RLock()

    def _etag(self, key):
        return '"' + hashlib.md5(self.objects[key], usedforsecurity=False).hexdigest() + '"'

    def get_object(self, Bucket, Key):
        with self.lock:
            if Key not in self.objects:
                raise ClientError({"Error": {"Code": "NoSuchKey"},
                                   "ResponseMetadata": {"HTTPStatusCode": 404}}, "GetObject")
            return {"Body": io.BytesIO(self.objects[Key]), "ETag": self._etag(Key)}

    def put_object(self, Bucket, Key, Body, **kwargs):
        content = Body.read() if hasattr(Body, "read") else Body
        with self.lock:
            match, absent = kwargs.get("IfMatch"), kwargs.get("IfNoneMatch")
            if match is not None and absent is not None:
                raise ClientError({"Error": {"Code": "InvalidRequest"},
                                   "ResponseMetadata": {"HTTPStatusCode": 400}}, "PutObject")
            if ((absent == "*" and Key in self.objects) or
                    (match is not None and (Key not in self.objects or self._etag(Key) != match))):
                raise ClientError({"Error": {"Code": "PreconditionFailed"},
                                   "ResponseMetadata": {"HTTPStatusCode": 412}}, "PutObject")
            self.objects[Key] = content
            self.metadata[Key] = kwargs.get("Metadata", {})
            return {"ETag": self._etag(Key)}

    def head_object(self, Bucket, Key):
        with self.lock:
            return {"ContentLength": len(self.objects[Key]), "Metadata": self.metadata[Key], "ETag": self._etag(Key)}

    def download_file(self, bucket, key, target):
        Path(target).write_bytes(self.get_object(Bucket=bucket, Key=key)["Body"].read())


class BronzeTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.gettempdir()) / f"oulad-bronze-test-{uuid4().hex}"
        self.root.mkdir()
        self.addCleanup(shutil.rmtree, self.root)
        self.raw = self.root / "raw"
        self.raw.mkdir()
        self.config = StorageConfig("http://localhost:9000", "us-east-1", "oulad",
                                    {"bronze": "bronze", "silver": "silver", "gold": "gold"},
                                    "test-user", "test-secret")

    def fixtures(self):
        # Small synthetic fixtures test control flow; they are not reported as OULAD results.
        for name, (schema, _) in SCHEMA.items():
            values = ["39605099" if c == "sum_click" else "x" for c in schema.split()]
            (self.raw / f"{name}.csv").write_text(
                schema.replace(" ", ",") + "\n" + ",".join(values) + "\n", encoding="utf-8")
        return {n: {**v, "rows": 1} for n, v in snapshot(self.raw).items()}

    def run_snapshot(self, expected, client):
        with contextlib.redirect_stdout(io.StringIO()):
            return run_bronze(self.raw, expected, self.config, client,
                              self.root / "cache", self.root / "reports")

    def test_values_nulls_negative_days_multiplicity_and_ordinality_survive(self):
        path = self.raw / "studentVle.csv"
        columns = SCHEMA["studentVle"][0].split()
        path.write_text(",".join(columns) + "\n"
                        '"A,\nA",2013J,0001,1,-1,2\n'
                        '"A,\nA",2013J,0001,1,-1,2\n'
                        'AAA,2013J,0002,1,,""\n', encoding="utf-8")
        digest = checksum(path)
        parquet = self.root / "test.parquet"
        with duckdb.connect(config={"threads": 1}) as db:
            convert_table(db, path, parquet, digest, columns)
            stats = verify_table(db, path, parquet, digest, columns, 3, clicks=True)
            self.assertEqual(stats["sum_click"], 4)
            self.assertEqual(stats["null_counts"]["date"], 1)
            self.assertEqual(stats["null_counts"]["sum_click"], 1)
            rows = db.execute("SELECT id_student,date,sum_click,source_row_number "
                              "FROM stored ORDER BY source_row_number").fetchall()
            self.assertEqual(rows, [("0001", "-1", "2", 1),
                                    ("0001", "-1", "2", 2), ("0002", None, None, 3)])

    def test_exact_verification_detects_changes_even_when_count_and_click_total_match(self):
        expected = self.fixtures()
        path = self.raw / "studentVle.csv"
        parquet, bad = self.root / "ok.parquet", self.root / "bad.parquet"
        columns = SCHEMA["studentVle"][0].split()
        with duckdb.connect() as db:
            convert_table(db, path, parquet, expected["studentVle"]["sha256"], columns)
            db.read_parquet(str(parquet)).create_view("original")
            db.execute("COPY (SELECT * REPLACE ('changed' AS code_module) FROM original) "
                       "TO ? (FORMAT PARQUET)", [str(bad)])
            with self.assertRaises(ValueError):
                verify_table(db, path, bad, expected["studentVle"]["sha256"], columns, 1, clicks=True)

    def test_rerun_reuses_snapshot_without_publishing_extra_parts_or_pointer(self):
        expected = self.fixtures()
        client = MemoryS3()
        first = self.run_snapshot(expected, client)
        first_keys = set(client.objects)
        second = self.run_snapshot(expected, client)
        self.assertEqual((first["status"], second["status"]), ("published", "reused"))
        self.assertFalse(second["pointer_updated"])
        stable_keys = lambda keys: {k for k in keys if not k.startswith("quality/")}
        self.assertEqual(stable_keys(first_keys), stable_keys(client.objects))
        self.assertEqual(sum(k.endswith(".parquet") for k in client.objects), 7)

    def test_failure_does_not_publish_partial_snapshot_and_can_be_retried(self):
        expected, client = self.fixtures(), MemoryS3()
        original = convert_table

        def fail_second(db, source, *args):
            if source.stem == "courses":
                raise OSError("Injected failure")
            return original(db, source, *args)

        with patch("src.extract.bronze.convert_table", side_effect=fail_second):
            with self.assertRaises(OSError):
                self.run_snapshot(expected, client)
        self.assertNotIn("published/bronze.json", client.objects)
        self.assertFalse(any(k.startswith("manifests/") for k in client.objects))
        report = json.loads(next((self.root / "reports").glob("*.json")).read_text())
        self.assertEqual(report["status"], "failed")
        self.assertEqual(self.run_snapshot(expected, client)["status"], "published")

    def test_changed_source_checksum_is_rejected_before_any_parquet_upload(self):
        expected, client = self.fixtures(), MemoryS3()
        expected["courses"]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            self.run_snapshot(expected, client)
        self.assertFalse(any(k.endswith(".parquet") for k in client.objects))

    def test_null_semantics_mismatch_blocks_publication(self):
        expected, client = self.fixtures(), MemoryS3()
        expected["courses"]["column_profile"] = {
            name: {"nulls": 1 if name == "code_module" else 0}
            for name in SCHEMA["courses"][0].split()}
        with self.assertRaises(ValueError):
            self.run_snapshot(expected, client)
        self.assertNotIn("published/bronze.json", client.objects)
        self.assertFalse(any(k.startswith("manifests/") for k in client.objects))
