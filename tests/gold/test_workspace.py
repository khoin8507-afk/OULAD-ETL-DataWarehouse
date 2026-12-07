"""Workspace guard regression; real nested Windows ACL smoke is in operator verification."""
import base64
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from scripts import run_gold_staging as runner

class GoldWorkspaceTests(unittest.TestCase):
    def test_existing_directory_is_rejected_before_acl_calls(self):
        with patch.object(runner.subprocess,'run') as call:
            with self.assertRaises(runner.GoldSourceError):runner.check_workspace(Path(__file__).parent)
            self.assertFalse(call.called)
    def test_repository_target_is_rejected(self):
        with patch.object(runner.subprocess,'run') as call:
            with self.assertRaises(runner.GoldSourceError):runner.check_workspace(runner.ROOT/'new-synthetic-never-created')
            self.assertFalse(call.called)
    def test_windows_new_descriptor_not_old_acl_repair(self):
        if runner.os.name!='nt':self.skipTest('Windows-specific creation contract')
        with tempfile.TemporaryDirectory() as t:
            target=Path(t)/'new';scripts=[]
            def invoke(args,**kw):
                scripts.append(base64.b64decode(args[-1]).decode('utf-16le'));target.mkdir();return SimpleNamespace(returncode=0)
            with patch.object(runner.subprocess,'run',side_effect=invoke):self.assertEqual(runner.check_workspace(target),target.resolve())
            s=scripts[0];self.assertIn('SetOwner($sid)',s);self.assertIn('SetAccessRuleProtection($true,$false)',s);self.assertIn('CreateDirectory($target,$fresh)',s);self.assertNotIn('SetAccessControl(',s);self.assertNotIn('Set-Acl',s)
    def test_failed_creation_does_not_fall_back_to_mkdir(self):
        if runner.os.name!='nt':self.skipTest('Windows-specific creation contract')
        with tempfile.TemporaryDirectory() as t:
            target=Path(t)/'new'
            with patch.object(runner.subprocess,'run',return_value=SimpleNamespace(returncode=1)):
                with self.assertRaises(runner.GoldSourceError):runner.check_workspace(target)
            self.assertFalse(target.exists())
