"""Serve locally with Prefect Cloud; no pool, serverless or automatic schedule."""
import argparse
from src.orchestration.flows import warehouse_flow
from src.orchestration.runtime import load_runtime


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--deployment', required=True)
    args = p.parse_args()
    import re
    if not re.fullmatch('oulad-g5-[a-z0-9-]{1,48}', args.deployment):
        raise ValueError('Invalid owned deployment name')
    load_runtime()
    warehouse_flow.serve(name=args.deployment, schedules=[], limit=1,
                         global_limit=None, webserver=False, pause_on_shutdown=True)


if __name__ == '__main__':
    main()
