"""Local Prefect Runner orchestration; schedules and publication are absent."""
from pathlib import Path
from uuid import uuid4
from prefect import flow, task, get_run_logger
from prefect.cache_policies import NO_CACHE
from prefect.runtime import flow_run
import json
from src.orchestration.pipeline_control import execute_stages
from src.orchestration.runtime import load_runtime, run_stage, validate_run
from src.orchestration.supervision import single_run


@task(name='verified-etl-stage', retries=0, persist_result=False,
      cache_policy=NO_CACHE, log_prints=False)
def stage_task(stage: str, run_key: str, mode: str, prior: dict | None):
    # execute_stages owns the bounded transport-only retry policy; no nested
    # Prefect retries multiply attempts or blindly rerun failed integrity checks.
    get_run_logger().info('Starting %s (%s)', stage, mode)
    result = run_stage(stage, run_key, mode, prior)
    get_run_logger().info('Verified %s; publication disabled', stage)
    return result


@flow(name='oulad-bronze-silver-gold', retries=0, timeout_seconds=7200,
      persist_result=False, log_prints=False)
def warehouse_flow(run_key: str, mode: str = 'verify-reuse'):
    validate_run(mode, run_key)
    _, _, config = load_runtime()
    with single_run(Path(config['work_root']) / 'pipeline.lock'):
        results = execute_stages(lambda stage, prior: stage_task(stage, run_key, mode, prior))
        summary = {'run_key': run_key, 'mode': mode, 'stages': results,
                   'production_publication': False, 'schedule_enabled': False}
        if flow_run.id is not None:
            path = Path(config['work_root']) / run_key / ('cloud-run-' + str(flow_run.id) + '.json')
            with path.open('x', encoding='utf-8') as f:
                json.dump({**summary, 'flow_run_id': str(flow_run.id), 'execution': 'local-process'}, f)
    return summary
