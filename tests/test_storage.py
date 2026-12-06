import os
import hashlib
import io
import json
import unittest
from unittest.mock import Mock, patch

from botocore.exceptions import ClientError

from src.load.storage import ensure_private_bucket, load_config
from scripts.init_storage import verify_probe


def error(code, status):
    return ClientError({"Error": {"Code": code},
                        "ResponseMetadata": {"HTTPStatusCode": status}}, "S3")


class StorageTest(unittest.TestCase):
    def settings(self, **updates):
        values = {
            "S3_ENDPOINT": "http://127.0.0.1:9000", "S3_REGION": "us-east-1",
            "S3_BUCKET": "oulad", "S3_BRONZE_PREFIX": "bronze",
            "S3_SILVER_PREFIX": "silver", "S3_GOLD_PREFIX": "gold",
            "S3_IDENTITY_ROLE":"build", "S3_ACCESS_KEY":"build-test-user", "S3_SECRET_KEY":"test-only-not-a-secret",
        }
        values.update(updates)
        return values

    def config(self, values):
        with patch.dict(os.environ, {}, clear=True), patch(
                "src.load.storage.dotenv_values", return_value=values):
            return load_config()

    def client(self):
        client = Mock()
        client.get_bucket_policy.side_effect = error("NoSuchBucketPolicy", 404)
        client.get_bucket_acl.return_value = {
            "Grants": [{"Grantee": {"Type": "CanonicalUser"}, "Permission": "FULL_CONTROL"}]}
        return client

    def test_nonroot_credentials_and_hidden_repr(self):
        config = self.config(self.settings())
        self.assertEqual(config.bucket, "oulad")
        self.assertEqual(config.prefixes["bronze"], "bronze")
        self.assertNotIn("test-only-not-a-secret", repr(config))
        self.assertNotIn("build-test-user", repr(config))

    def test_explicit_s3_credentials_and_environment_precedence(self):
        with patch.dict(os.environ, {"S3_BUCKET": "oulad-test"}, clear=True), patch(
                "src.load.storage.dotenv_values",
                return_value=self.settings(S3_ACCESS_KEY="dedicated", S3_SECRET_KEY="dedicated-test")):
            config = load_config()
        self.assertEqual(config.bucket, "oulad-test")
        self.assertEqual(config.access_key, "dedicated")

    def test_partial_credentials_and_overlapping_prefixes_are_rejected(self):
        with self.assertRaises(ValueError):
            self.config(self.settings(S3_ACCESS_KEY="incomplete",S3_SECRET_KEY=""))
        with self.assertRaises(ValueError):
            self.config(self.settings(S3_SILVER_PREFIX="bronze/silver"))
        with self.assertRaises(ValueError):
            self.config(self.settings(S3_ENDPOINT="http://user:password@host:9000"))

    def test_repeated_bootstrap_does_not_create_existing_bucket(self):
        client = self.client()
        client.head_bucket.side_effect = [error("404", 404), {}]
        self.assertTrue(ensure_private_bucket(client, "oulad"))
        self.assertFalse(ensure_private_bucket(client, "oulad"))
        client.create_bucket.assert_called_once_with(Bucket="oulad")
        client.delete_bucket.assert_not_called()
        client.put_bucket_policy.assert_not_called()

    def test_forbidden_is_not_mistaken_for_missing_bucket(self):
        client = self.client()
        client.head_bucket.side_effect = error("403", 403)
        with self.assertRaises(ClientError):
            ensure_private_bucket(client, "oulad")
        client.create_bucket.assert_not_called()

    def test_concurrent_creation_already_owned_is_safe(self):
        client = self.client()
        client.head_bucket.side_effect = [error("404", 404), {}]
        client.create_bucket.side_effect = error("BucketAlreadyOwnedByYou", 409)
        self.assertFalse(ensure_private_bucket(client, "oulad"))
        self.assertEqual(client.head_bucket.call_count, 2)

    def test_existing_policy_and_group_acl_are_rejected_without_changes(self):
        client = self.client()
        client.get_bucket_policy.side_effect = None
        client.get_bucket_policy.return_value = {"Policy": '{"Statement":[]}'}
        with self.assertRaises(RuntimeError):
            ensure_private_bucket(client, "oulad")
        client.delete_bucket_policy.assert_not_called()
        client = self.client()
        client.get_bucket_acl.return_value = {"Grants": [{"Grantee": {"Type": "Group"}}]}
        with self.assertRaises(RuntimeError):
            ensure_private_bucket(client, "oulad")
        client.put_bucket_acl.assert_not_called()

    def test_probe_cleanup_rejects_a_key_outside_its_own_namespace(self):
        client = self.client()
        config = self.config(self.settings())
        with patch("scripts.init_storage.STATE") as state:
            state.read_text.return_value = json.dumps({
                "endpoint": config.endpoint, "bucket": config.bucket,
                "key": "bronze/existing-data.parquet", "sha256": "unused"})
            with self.assertRaises(RuntimeError):
                verify_probe(client, config)
        client.delete_object.assert_not_called()

    def test_probe_cleanup_checks_content_and_removes_only_its_object(self):
        client = self.client()
        config = self.config(self.settings())
        probe = "a" * 32
        key = f"_checks/step-3-4/{probe}.bin"
        client.get_object.return_value = {"Body": io.BytesIO(b"probe")}
        client.head_object.side_effect = [
            {"Metadata": {"oulad-probe": probe}}, error("404", 404)]
        with patch("scripts.init_storage.STATE") as state, patch(
                "scripts.init_storage.verify_anonymous_denied"):
            state.read_text.return_value = json.dumps({
                "endpoint": config.endpoint, "bucket": config.bucket, "key": key,
                "sha256": hashlib.sha256(b"probe").hexdigest()})
            verify_probe(client, config)
            state.unlink.assert_called_once()
        client.delete_object.assert_called_once_with(Bucket="oulad", Key=key)
        client.delete_bucket.assert_not_called()
