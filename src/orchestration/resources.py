"""Plan disk before launching ETL; keep existing 10 GiB stage gates intact."""
from pathlib import Path
import platform

GIB = 1024 ** 3
STAGES = ('staging', 'dimensions', 'facts', 'marts', 'kpis', 'serving')


def capacity_plan(free_bytes, retained_bytes, *, observed_spill_bytes=0,
                  spill_limit_bytes=8 * GIB):
    values = [free_bytes, observed_spill_bytes, spill_limit_bytes, *retained_bytes.values()]
    if (any(isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0
            or v != v or v == float('inf') for v in values)
            or set(retained_bytes) - set(STAGES)
            or observed_spill_bytes > spill_limit_bytes):
        raise ValueError('Invalid disk planning measurement')
    free_bytes = int(free_bytes)
    retained = 0
    stages = {}
    for name in STAGES:
        before = free_bytes - retained
        stages[name] = {'projected_free_before_bytes': before,
                        'ten_gib_gate_pass': before >= 10 * GIB}
        retained += int(retained_bytes.get(name, 0))
    # Retain all accepted outputs. One GiB planning margin covers journals/logs,
    # not an OS free-space guarantee; remeasure immediately before each stage.
    peak_bound = retained + int(spill_limit_bytes) + GIB
    return {'initial_gate_pass': free_bytes >= 10 * GIB,
            'full_build_allowed': all(s['ten_gib_gate_pass'] for s in stages.values())
                                  and free_bytes >= peak_bound,
            'gate_bytes': 10 * GIB, 'stages': stages,
            'retained_estimate_bytes': retained,
            'historical_observed_spill_bytes': int(observed_spill_bytes),
            'configured_spill_limit_bytes': int(spill_limit_bytes),
            'planning_margin_bytes': GIB,
            'estimated_peak_increment_bytes': peak_bound,
            'minimum_planned_start_bytes': max(peak_bound, 10 * GIB + retained),
            'estimate_kind': 'conservative_planning_bound_not_measured_peak',
            'deletion_performed': False}


def executable_path(venv, name, *, system=None):
    if name not in ('python', 'dbt', 'prefect'):
        raise ValueError('Unsupported runtime executable')
    system = platform.system() if system is None else system
    if system not in ('Windows', 'Linux', 'Darwin'):
        raise ValueError('Unsupported runtime platform')
    return (Path(venv) / ('Scripts' if system == 'Windows' else 'bin') /
            (name + '.exe' if system == 'Windows' else name)).as_posix()
