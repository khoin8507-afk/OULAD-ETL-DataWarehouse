"""Invoke flow.fn with synthetic stages, never a Cloud API or ETL executable."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import hashlib, json, os, sys, types
from src.orchestration import flows
from src.orchestration.runtime import validate_run
from src.orchestration.runtime import load_runtime


class FlowTests(unittest.TestCase):
    def test_sequential_flow_has_no_publication(self):
        with tempfile.TemporaryDirectory() as folder:
            seen = []
            def stage(name, key, mode, prior):
                seen.append(name)
                return {'stage': name, 'sha256': 'a' * 64}
            with patch.object(flows, 'load_runtime', return_value=(None, None, {'work_root': folder})), patch.object(flows, 'stage_task', side_effect=stage):
                r = flows.warehouse_flow.fn('a' * 32, 'verify-reuse')
            self.assertEqual(seen, ['bronze', 'silver', 'gold'])
            self.assertFalse(r['production_publication'])
            self.assertFalse(r['schedule_enabled'])

    def test_bad_parameters_fail_before_config_access(self):
        with patch.object(flows, 'load_runtime', side_effect=AssertionError('Configuration must not be read')):
            for mode, key in [('publish', 'a' * 32), ('isolated-build', '../bad'), ('verify-reuse', '')]:
                with self.assertRaises(ValueError): flows.warehouse_flow.fn(key, mode)

    def test_no_nested_automatic_retries_or_persistent_results(self):
        self.assertEqual(flows.stage_task.retries, 0)
        self.assertFalse(flows.stage_task.persist_result)
        self.assertFalse(flows.warehouse_flow.persist_result)
        self.assertEqual(flows.warehouse_flow.retries, 0)

    def test_private_runtime_config_cannot_be_in_repository(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); path = root/'runtime.private.json'
            path.write_text(json.dumps({'contract':'oulad-g5-runtime-v1','repository':str(root),'source_hashes':{'missing':'a'*64}}))
            values = {'OULAD_ORCHESTRATION_CONFIG':str(path),'OULAD_ORCHESTRATION_CONFIG_SHA256':hashlib.sha256(path.read_bytes()).hexdigest()}
            with patch.dict(os.environ, values), patch.dict(sys.modules, {'src.load.private_config':types.SimpleNamespace(assert_private_file=lambda _:None)}):
                with self.assertRaisesRegex(ValueError, 'outside repository'): load_runtime()


if __name__ == '__main__': unittest.main()
