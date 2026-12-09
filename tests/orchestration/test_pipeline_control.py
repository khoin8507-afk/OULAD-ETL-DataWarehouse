"""Synthetic scheduling/failure cases, never actual ETL or Cloud calls."""
from pathlib import Path
import unittest
from src.orchestration.pipeline_control import pipeline_capacity, execute_stages, TransientStageError
from src.orchestration.resources import GIB


class PipelineControlTests(unittest.TestCase):
    def test_whole_pipeline_includes_upstream_budgets(self):
        sizes = {'staging': 40_709_886, 'dimensions': 8_944_652, 'facts': 1_188_306_322,
                 'marts': 793_491_869, 'kpis': 791_427_428, 'serving': 605_970_601}
        p = pipeline_capacity(48 * GIB, sizes, silver_cap_bytes=8 * GIB)
        self.assertTrue(p['full_build_allowed'])
        self.assertGreater(p['required_start_bytes'], 21 * GIB)
        self.assertEqual(p['upstream_retained_cap_bytes'], 12 * GIB)

    def test_gold_only_space_is_not_whole_pipeline_space(self):
        self.assertFalse(pipeline_capacity(14 * GIB, {'facts': 3 * GIB})['full_build_allowed'])

    def test_empty_gold_measurement_rejected(self):
        with self.assertRaises(ValueError):
            pipeline_capacity(30 * GIB, {})

    def test_unknown_silver_profile_blocks_full_build_even_with_free_disk(self):
        result=pipeline_capacity(100*GIB,{'facts':GIB})
        self.assertFalse(result['full_build_allowed'])
        self.assertFalse(result['resource_profile_supplied'])

    def test_invalidated_two_gib_cap_is_rejected(self):
        with self.assertRaises(ValueError):
            pipeline_capacity(100*GIB,{'facts':GIB},silver_cap_bytes=2*GIB)

    def test_success_is_sequential_and_pins_prior_result(self):
        seen = []
        def stage(name, prior):
            seen.append((name, prior))
            return {'stage': name, 'sha256': str(len(seen)) * 64}
        result = execute_stages(stage, sleep=lambda _: None)
        self.assertEqual([n for n, _ in seen], ['bronze', 'silver', 'gold'])
        self.assertIsNone(seen[0][1])
        self.assertEqual(seen[1][1]['stage'], 'bronze')
        self.assertEqual(result['gold']['stage'], 'gold')

    def test_each_stage_failure_prevents_downstream(self):
        for failed in ('bronze', 'silver', 'gold'):
            seen = []
            def stage(name, prior):
                seen.append(name)
                if name == failed:
                    raise ValueError('Synthetic integrity failure')
                return {'stage': name}
            with self.assertRaises(ValueError):
                execute_stages(stage, sleep=lambda _: None)
            self.assertEqual(seen[-1], failed)

    def test_transient_retry_is_bounded(self):
        calls = []
        delays = []
        def stage(name, prior):
            calls.append(name)
            raise TransientStageError('Temporary stage transport failure')
        with self.assertRaises(TransientStageError):
            execute_stages(stage, sleep=delays.append)
        self.assertEqual(calls, ['bronze'] * 3)
        self.assertEqual(delays, [5, 15])

    def test_integrity_failure_is_never_retried(self):
        calls = []
        def stage(name, prior):
            calls.append(name)
            raise ValueError('Synthetic checksum mismatch')
        with self.assertRaises(ValueError):
            execute_stages(stage, sleep=lambda _: self.fail('Unexpected retry'))
        self.assertEqual(calls, ['bronze'])

    def test_retry_does_not_rerun_upstream(self):
        calls = []
        def stage(name, prior):
            calls.append(name)
            if calls == ['bronze', 'silver']:
                raise TransientStageError('Synthetic network failure')
            return {'stage': name}
        execute_stages(stage, sleep=lambda _: None)
        self.assertEqual(calls, ['bronze', 'silver', 'silver', 'gold'])


if __name__ == '__main__':
    unittest.main()
