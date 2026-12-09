"""Sequential stage controls shared by local tests and Prefect tasks."""
import time
from src.orchestration.resources import capacity_plan, GIB


class TransientStageError(RuntimeError):
    """Only an explicitly classified transport failure may be retried."""


def pipeline_capacity(free_bytes, gold_retained_bytes, *, silver_cap_bytes=None, bronze_cap_bytes=4*GIB, gold_cap_bytes=16*GIB):
    if not gold_retained_bytes or not any(gold_retained_bytes.values()):
        raise ValueError('Gold capacity evidence required')
    # Fresh CSV Bronze retains its own conversion/readback cache.
    supplied = silver_cap_bytes is not None
    if supplied and (type(silver_cap_bytes) is not int or silver_cap_bytes < 4 * GIB):
        raise ValueError('Silver full-build profile must replace the invalidated 2 GiB budget')
    # Four GiB is a planning floor, NOT a measured peak or an implicit approval.
    # A supplied higher ceiling remains a sampled stop threshold on the target.
    if any(type(v) is not int or v < GIB for v in (bronze_cap_bytes,gold_cap_bytes)):
        raise ValueError('Explicit valid stage caps required')
    bronze_cap, silver_cap = bronze_cap_bytes, silver_cap_bytes if supplied else 4 * GIB
    gold = capacity_plan(max(0, free_bytes - bronze_cap - silver_cap), gold_retained_bytes)
    monitored_gold_cap = max(gold_cap_bytes, gold['estimated_peak_increment_bytes'])
    required = max(bronze_cap + silver_cap + gold['minimum_planned_start_bytes'], bronze_cap + silver_cap + monitored_gold_cap + 10*GIB)
    return {'full_build_allowed': supplied and free_bytes >= required and gold['full_build_allowed'],
            'resource_profile_supplied': supplied,
            'admission_reason': 'Explicit target profile and disk gates required' if supplied else 'Full build blocked: Silver peak/profile unverified',
            'required_start_bytes': required, 'free_bytes': free_bytes,
            'bronze_directory_cap_bytes': bronze_cap,
            'silver_directory_cap_bytes': silver_cap,
            'upstream_retained_cap_bytes': bronze_cap + silver_cap,
            'peak_increment_bound_bytes': bronze_cap + silver_cap + monitored_gold_cap,
            'gold_plan_after_upstream_caps': gold,
            'estimate_kind': 'budget_estimate_with_sampled_monitor_not_filesystem_quota',
            'requires_active_directory_budget_monitor': True}


def execute_stages(stage, *, sleep=time.sleep):
    results = {}
    prior = None
    for name in ('bronze', 'silver', 'gold'):
        for attempt in range(3):
            try:
                prior = stage(name, prior)
                results[name] = prior
                break
            except TransientStageError:
                if attempt == 2:
                    raise
                sleep((5, 15)[attempt])
    return results
