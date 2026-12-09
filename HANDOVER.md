# Technical Handover — OULAD research product

Final research release target: **`v1.0.0-research-complete`**. Completion is confirmed by the annotated tag/peeled commit on remote and the final `G7_COMPLETE / TECHNICAL_PROJECT_COMPLETE` native checkpoint. Do not infer a successful push from this document alone. This is research-scope completion, not production-ready certification.

## Progress and effective checkpoint

| Milestone | Effective state |
|---|---|
| G0–G3 | PASS, user-accepted foundation/ingestion/Silver baseline; v0.1.0-silver-hardened clone evidence |
| G4 | PASS, v0.2.0-gold-warehouse; Gold publication, Star Schema and KPI |
| G5 | G5_COMPLETE, v0.3.0-prefect-orchestration; Azure full CSV lineage and verification-only operation |
| G6 | G6_COMPLETE, v0.4.0-superset-dashboard; readonly serving, Dashboard and operational reproduction |
| G7.1–G7.4 | Requirements/evidence/runbooks/report handover and final release gates; see final acceptance/checkpoint |
| G7.5 | Complete only after verified v1.0.0-research-complete commit/tag and clean tree |

Accepted baseline before G7: `671feb0360910ee181e03f53b9971613b789792b`, clean working tree. G7 changes are documentation, aggregate evidence and the offline handover validator; no ETL/KPI/dependency/IAM/data change. Resolve final HEAD with `git rev-parse 'v1.0.0-research-complete^{}'` and compare to the retained release receipt. [Release ledger](reports/final_system/test_release_ledger.json) records the four predecessor tags and commits; do not sum overlapping test suites.

Start with [FINAL_SYSTEM_ACCEPTANCE.md](FINAL_SYSTEM_ACCEPTANCE.md), [requirements matrix](docs/final_requirements_matrix.md), [technical runbook](docs/technical_handover.md), [research evidence](docs/research_evidence.md), [demo guide](docs/demo_and_dashboard_guide.md) and [Word report handover](docs/word_report_handover.md). No Word file was edited.

## Running and stopped components

G7 read-only state capture: 09/12/2026 23:08 UTC+7. VM `oulad-g5-e2e` running; Data Disk free 229.461 GiB. Containers `oulad-g5-python`, `oulad-g5-minio`, `oulad-g6-superset`, `oulad-g6-metadata` running; MinIO/Superset HTTP healthy, no effective public/host ports. PostgreSQL and Superset preserve their existing image/network/config. Offline G6 reproduction container is stopped, evidence retained.

Both owned Prefect deployments are paused, schedules 0, work pool null; no active owned flow run; runner stopped. This is a captured state, not a future availability guarantee. Auto Shutdown stays 02:00 UTC+7. Do not unpause/start a runner or change shutdown as a handover check.

Dashboard URL on the operator PC is <http://127.0.0.1:18088/superset/dashboard/oulad-learning-analytics/> through the existing host-key-pinned SSH tunnel. Verify a private container IP after recreation before rebuilding the tunnel. Preserve default filters after a demo. Login/credentials remain in owner-only external files and are not included here.

## Secrets, security and recovery rules

- Preserve original HMAC v1 and registry sequence/history; do not generate replacement keys, bootstrap a new registry, rotate, or copy raw credentials into Git/chat/log/argv.
- tmpfs HMAC/registry and Prefect profile are lost after VM reboot/deallocation. Restore encrypted backups with independent trust/checksum and hidden passphrases, verify binding/6 cases, then authorize Prefect separately if needed. Dashboard-only serving does not require ETL secret recovery.
- Persistent Data Disk holds accepted MinIO/IAM/objects, runtime configs/source/venvs, PostgreSQL metadata, Superset SECRET_KEY/login and immutable Gold serving copy. Verify mount before starting existing containers. Do not reinstall/init existing metadata or run `down -v`.
- Keep role IAM/ACL and dependency locks; Bronze exception stays disabled/deny-only. No broader SSH/NSG permission or Internet Superset port. Gold remains read-only, quality/integrity/CAS gates mandatory.
- Resume only from reconciled valid checkpoints; preserve fail-stop evidence and immutable receipts. No unconditional publication or automatic rollback. A failed outer command may already have committed CAS; inspect journals first.

## Evidence and reproducibility

Versioned aggregate evidence is under `reports/final_system/`, `reports/orchestration/`, `reports/superset/`; screenshots and the clean Superset export remain in the repository. `historical/` holds frozen producers. Offline metadata import twice/bootstrap twice retained 2 datasets, 11 charts and 1 dashboard, seven KPI queries and export PASS; Superset-only restart persistence PASS. New G7 validation is read-only:

```powershell
python -B scripts/verify_handover.py
```

Operator-native evidence and frozen one-shot wrappers live outside Git under the operator's Codex outputs and private OULAD evidence directories. Their pinned baseline may precede the final release; do not rerun an old wrapper against a new HEAD without fresh reconciliation. The local operator catalog is retained with the G7 checkpoint. Missing private backups/credentials block recovery; do not substitute public examples or synthetic data.

## Remaining limitations and next step

No blocker to the accepted research deliverable remains once final release gates pass. Actual Azure cost is unavailable due HTTP429, not zero; no repeat query in G7. Warm/uncontrolled caches, sampled memory/disk, missing continuous pipeline wall/peak, untested cross-machine DR, viewer-role design and load-capacity/browser matrix remain declared limits. Clear All has a transient display/query-mask state; explicit selection + Apply is the stable demo path.

Next step is user acceptance of the final technical release and updating the Word report from the handed-over material. Stop technical execution at G7_COMPLETE. Do not rerun G0–G6, Full Build, benchmark, publication, IAM/locks or audits simply to refresh evidence; do not delete Azure resources/data, start G8, or infer approval for new functionality/hardening.
