"""Regression for the pinned admin SDK's real exception shape; no credentials/network."""
import json
import unittest
from types import SimpleNamespace
from src.load.minio_admin import admin_error_code


MinioAdminException=type('MinioAdminException',(Exception,),{'__module__':'minio.error'})


def sdk_error(status,body):
    e=MinioAdminException();e._code=status;e._body=body;return e


class AdminSdkErrors(unittest.TestCase):
    def test_user_absent(self):
        self.assertEqual(admin_error_code(sdk_error('404',json.dumps({'Code':'XMinioAdminNoSuchUser'}))),'XMinioAdminNoSuchUser')

    def test_policy_absent(self):
        self.assertEqual(admin_error_code(sdk_error('404',json.dumps({'Code':'XMinioAdminNoSuchPolicy'}))),'XMinioAdminNoSuchPolicy')

    def test_denied_is_not_absence(self):
        self.assertIsNone(admin_error_code(sdk_error('403',json.dumps({'Code':'XMinioAdminNoSuchUser'}))))

    def test_server_failure_is_not_absence(self):
        self.assertIsNone(admin_error_code(sdk_error('500',json.dumps({'Code':'XMinioAdminNoSuchPolicy'}))))

    def test_malformed_body_is_not_absence(self):
        for body in ('not-json','[]','null','{}','{"Code":42}'):
            with self.subTest(body=body):self.assertIsNone(admin_error_code(sdk_error('404',body)))

    def test_unknown_error_is_not_absence(self):
        self.assertIsNone(admin_error_code(sdk_error('404',json.dumps({'Code':'AccessDenied'}))))

    def test_oversized_body_is_not_parsed(self):
        self.assertIsNone(admin_error_code(sdk_error('404',' '*65537)))

    def test_existing_adapter_shape_preserved(self):
        self.assertEqual(admin_error_code(SimpleNamespace(code='NoSuchUser')),'NoSuchUser')


if __name__=='__main__':unittest.main()
