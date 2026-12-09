import types,unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch
from scripts import orchestration_stage as stage
COUNTS={'assessments':206,'courses':22,'studentAssessment':173912,'studentInfo':32593,'studentRegistration':32593,'studentVle':10655280,'vle':6364}
class FreshBronzeTests(unittest.TestCase):
 def run_case(self,source='approved',fail_runner=False,fail_verify=False):
  cfg=types.SimpleNamespace(bucket='isolated',prefixes={'bronze':'bronze','silver':'silver','gold':'gold'})
  manifest={'source_version':'approved','status':'complete','dataset_version':'new','tables':{n:{'rows':c} for n,c in COUNTS.items()}}
  pointer={'dataset_version':'new','manifest_key':'manifests/new/bronze.json','manifest_sha256':'a'*64}
  with nullcontext('synthetic-work') as t,patch('src.extract.bronze.local_writer_lock',return_value=nullcontext()),patch('src.extract.oulad.source_identity',return_value=({},source)),patch('src.extract.bronze.run_bronze',return_value={'status':'published','total_rows':10900970}) as runner,patch('src.load.publication.get_json',return_value=(pointer,'etag')),patch.object(stage,'pinned_manifest',return_value=(b'new',manifest)),patch.object(stage,'verify_objects',side_effect=ValueError('bad readback') if fail_verify else None):
   if fail_runner:runner.side_effect=ValueError('synthetic gate failure')
   result=stage.build_bronze_csv({'raw_dir':t},cfg,object(),'a'*32,Path(t),{'source_version':'approved'})
   self.assertEqual(runner.call_count,1)
   args=runner.call_args.args
   self.assertEqual(args[0],Path(t));self.assertEqual(args[3].namespace,'candidates/bronze/'+'a'*32+'/')
   self.assertEqual(result['pointer'],pointer);self.assertEqual(result['build_mode'],'isolated_full_csv_bronze')
   self.assertFalse(result['production_pointer_updated'])
 def test_csv_runner_used_and_new_dataset_allowed(self):self.run_case()
 def test_wrong_csv_identity_rejected(self):
  with self.assertRaisesRegex(ValueError,'source'):self.run_case(source='changed')
 def test_runner_quality_failure_propagates(self):
  with self.assertRaisesRegex(ValueError,'gate'):self.run_case(fail_runner=True)
 def test_readback_integrity_failure_propagates(self):
  with self.assertRaisesRegex(ValueError,'readback'):self.run_case(fail_verify=True)
