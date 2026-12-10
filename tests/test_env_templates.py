"""Public blank templates only; no service, raw data or real credential access."""
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from src.load.storage import load_config

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_KEYS = {'.env.example': ['HMAC_KEY_FILE', 'HMAC_KEY_REGISTRY_FILE', 'HMAC_KEY_VERSION', 'OULAD_RAW_DIR', 'S3_BRONZE_PREFIX', 'S3_BUCKET', 'S3_BUILD_ACCESS_KEY_SHA256', 'S3_BUILD_CREDENTIALS_FILE', 'S3_ENDPOINT', 'S3_FORBIDDEN_ADMIN_ACCESS_KEY_SHA256', 'S3_GOLD_PREFIX', 'S3_PUBLISH_ACCESS_KEY_SHA256', 'S3_PUBLISH_CREDENTIALS_FILE', 'S3_REGION', 'S3_SILVER_PREFIX', 'S3_VERIFY_ACCESS_KEY_SHA256', 'S3_VERIFY_CREDENTIALS_FILE'], 'config/minio-admin.env.example': ['MINIO_ROOT_PASSWORD', 'MINIO_ROOT_USER', 'S3_BRONZE_PREFIX', 'S3_BUCKET', 'S3_ENDPOINT', 'S3_GOLD_PREFIX', 'S3_REGION', 'S3_SILVER_PREFIX'], 'dbt/.env.example': ['OULAD_GOLD_EXPECTED_MANIFEST_SHA256', 'OULAD_GOLD_EXPECTED_SILVER_DATASET', 'OULAD_GOLD_RUNTIME_CONFIG', 'OULAD_GOLD_WORK_DIR', 'OULAD_RUNTIME_ENV_FILE']}

class EnvTemplateTests(unittest.TestCase):
    def test_original_names_preserved_unique_and_all_values_blank(self):
        for name, expected in EXPECTED_KEYS.items():
            with self.subTest(template=name):
                entries = [line.split('=', 1) for line in (ROOT / name).read_text(encoding='utf-8').splitlines()
                           if line.strip() and not line.lstrip().startswith('#')]
                self.assertTrue(all(len(entry) == 2 and entry[1] == '' for entry in entries))
                self.assertEqual(sorted(entry[0] for entry in entries), expected)
                self.assertEqual(len(entries), len(set(entry[0] for entry in entries)))

    def test_blank_runtime_is_rejected_before_credentials_or_network(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, 'S3_ENDPOINT'):
                load_config(ROOT / '.env.example')

if __name__ == '__main__':
    unittest.main()
