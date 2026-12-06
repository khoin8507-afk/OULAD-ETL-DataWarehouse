import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from types import SimpleNamespace
from dotenv import dotenv_values

from scripts import minio_check


class MinioCheckTest(unittest.TestCase):
    def test_initialize_creates_credentials_without_overwriting_existing_env(self):
        root = Path(tempfile.gettempdir()) / f"oulad-minio-test-{uuid4().hex}"
        root.mkdir()
        self.addCleanup(shutil.rmtree, root)
        def fake_config(path):
            v=dotenv_values(path,interpolate=False)
            return SimpleNamespace(access_key=v['MINIO_ROOT_USER'],secret_key=v['MINIO_ROOT_PASSWORD'])
        def fake_write(directory,name,content,kind):
            p=Path(directory)/name
            with p.open('xb') as f:f.write(content)
            return p
        with patch.object(minio_check,'admin_config',side_effect=fake_config), patch.object(minio_check,'administrator_required'), patch.object(minio_check,'write_new_private',side_effect=fake_write), patch("sys.argv", ["minio_check", "--init-env", "--admin-env", str(root / "admin.env")]):
            minio_check.main()
            user, password = minio_check.credentials(root / "admin.env")
            before = (root / "admin.env").read_bytes()
            minio_check.main()
            self.assertEqual((root / "admin.env").read_bytes(), before)
            self.assertEqual(user, "oulad_admin")
            self.assertGreaterEqual(len(password), 32)

    def test_signed_s3_request_hashes_payload_and_does_not_send_password(self):
        with patch.object(minio_check, "urlopen") as open_url:
            open_url.return_value.__enter__.return_value.read.return_value = b"response"
            result = minio_check.signed_request("PUT", "/bucket/key", "test-user", "test-password", b"hello")
            request = open_url.call_args.args[0]
            headers = {k.lower(): v for k, v in request.header_items()}
            self.assertEqual(result, b"response")
            self.assertEqual(request.data, b"hello")
            self.assertEqual(headers["x-amz-content-sha256"], hashlib.sha256(b"hello").hexdigest())
            self.assertIn("/us-east-1/s3/aws4_request", headers["authorization"])
            self.assertNotIn("test-password", repr(headers))
