# Prefect Cloud orchestration

Use dedicated Python3.14.3 / Prefect3.9.6 environments, separate from Silver and Gold.
Windows lock: `requirements.lock` (106 packages). Explicit Linux locks:
`linux-locks/{silver,gold,prefect,admin}.lock` (43/65/105/72). Linux Prefect excludes
only the reviewed Windows pywin32 package; Silver retains exact43 installed packages
with colorama/tzdata inactive in the Linux marker closure. Never silently re-resolve,
upgrade or install SDKs into the wrong environment to make a probe work.

`python -B -m scripts.prepare_orchestration --help` prepares a NEW private config,
frozen producer and source/protected-input hashes. It performs no transforms or S3
writes. Supply approved current pointers/hashes and explicit 4/16/16GiB directory
caps for full builds. Retained Gold profile is a planning reference, not a Linux
peak measurement. Workspaces and all cache/spill must stay on the approved data disk.

`OULAD_ORCHESTRATION_CONFIG` and `OULAD_ORCHESTRATION_CONFIG_SHA256` select the
private config; `PREFECT_HOME` selects a private profile. Never pass API keys on argv
or to chat. Use the existing approved authentication/recovery workflow. Secrets,
raw CSV, registry, backups, private configs and run logs do not belong in Git/Cloud.

With the Prefect interpreter, `python -B -m scripts.serve_orchestration --deployment
oulad-g5-<owned-name>` uses guarded `flow.serve()`, limit1, schedules=[], no pool or
Serverless. It is a long-running local process, not a Windows/Azure managed service.

- `isolated-build` calls the real CSV Bronze runner, builds Silver from its exact
candidate and Gold from that Silver candidate; it does not publish canonical data.
- `verify-reuse` verifies published checksums/acceptance using the accepted Gold
workspace/producer. A new private config must pin current published B/S/G observations;
do not mutate old full-build config/receipts when publication changes its baseline.
- Same run key verifies immutable completed receipts again and creates only new
attempt/Cloud binding metadata. A receipt is not permission to skip checksum checks.

Sequential tasks use one local lock, bounded subprocess trees and per-stage deadlines.
Only classified transport failures retry (maximum2, delays5/15s). Integrity/auth/schema/
CAS/capacity failures stop. Linux groups/Windows Job Objects contain child trees.
The 10GiB gate stays; Azure admission160GiB and monitored caps4/16/16GiB are planning
bounds, not hard filesystem quotas. No automatic deletion or rollback occurs.

Keep the main guard on every serve entrypoint. Prefect task observations may arrive
after the terminal Flow state: query TaskRunFilter(flow_run_id) with a bounded wait,
still requiring all three Completed task IDs and Cloud/local receipt binding. Never
re-run a Completed flow merely because the controller's task query was incomplete.

Publication requires separately bound application approval, immutable manifests,
expected previous pointer and ETag, CAS, checksum/lineage readback and journals. It
is not a default task/scheduled action. No root runtime fallback. Any IAM exception
requires separate explicit scope and revocation; the accepted Azure exception is now
disabled and must remain so. See `docs/prefect_operations.md`.

Run fixtures with the dedicated Prefect environment (includes test-side dependencies
for synthetic checks already in its lock); tests are not real-data/full-build proof.
See `docs/g5_acceptance.md` for actual evidence, platform scope and measurement limits.
