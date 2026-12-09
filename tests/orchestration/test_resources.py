"""Synthetic capacity and platform cases; no ETL or real artifact writes."""
import unittest
from src.orchestration.resources import GIB, capacity_plan, executable_path


class ResourceTests(unittest.TestCase):
    def test_initial_gate_is_not_whole_build_permission(self):
        p = capacity_plan(int(11.55 * GIB), {'staging': .04 * GIB, 'dimensions': .01 * GIB,
            'facts': 1.11 * GIB, 'marts': .74 * GIB, 'kpis': .74 * GIB, 'serving': .56 * GIB},
            observed_spill_bytes=int(5.66 * GIB), spill_limit_bytes=8 * GIB)
        self.assertTrue(p['initial_gate_pass'])
        self.assertFalse(p['full_build_allowed'])
        self.assertLess(p['stages']['kpis']['projected_free_before_bytes'], 10 * GIB)

    def test_below_ten_gib_is_rejected(self):
        self.assertFalse(capacity_plan(10 * GIB - 1, {})['initial_gate_pass'])

    def test_spill_bound_cannot_be_ignored(self):
        p = capacity_plan(12 * GIB, {'facts': 4 * GIB}, spill_limit_bytes=8 * GIB)
        self.assertFalse(p['full_build_allowed'])
        self.assertGreater(p['estimated_peak_increment_bytes'], 12 * GIB)

    def test_capacity_without_spill_does_not_claim_a_cold_benchmark(self):
        p = capacity_plan(40 * GIB, {'facts': GIB}, observed_spill_bytes=GIB,
                          spill_limit_bytes=8 * GIB)
        self.assertTrue(p['full_build_allowed'])
        self.assertEqual(p['estimate_kind'], 'conservative_planning_bound_not_measured_peak')

    def test_invalid_measurements_fail_closed(self):
        for free, sizes in [(-1, {}), (20 * GIB, {'badstage': 1}), (20 * GIB, {'facts': -1})]:
            with self.assertRaises(ValueError):
                capacity_plan(free, sizes)

    def test_observed_spill_over_configuration_rejected(self):
        with self.assertRaises(ValueError):
            capacity_plan(40 * GIB, {}, observed_spill_bytes=9 * GIB, spill_limit_bytes=8 * GIB)

    def test_windows_and_posix_executable_paths(self):
        self.assertEqual(executable_path('/runtime', 'python', system='Windows'), '/runtime/Scripts/python.exe')
        self.assertEqual(executable_path('/runtime', 'dbt', system='Linux'), '/runtime/bin/dbt')

    def test_executable_allowlist(self):
        with self.assertRaises(ValueError):
            executable_path('/runtime', '../shell', system='Linux')


if __name__ == '__main__':
    unittest.main()
