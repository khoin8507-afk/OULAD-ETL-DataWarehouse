# G5 runtime evidence — final release subsequently accepted

G5_COMPLETE was confirmed at commit `001525b53d82c531ceae3a3be08850fad57b1819`, annotated tag `v0.3.0-prefect-orchestration`, remote and final ACL gates PASS. The detailed record below and its JSON retain their original pre-release boundary; do not interpret historical pending fields as current blockers. Effective release ledger: [final system ledger](../reports/final_system/test_release_ledger.json).

# G5 acceptance — evidence through G5.6, release gates pending

G5.1–G5.4: dedicated Windows/Linux runtime and Hobby serve accepted. Locks:
Silver43, Gold65, Prefect105Linux/106Windows, Admin72; Python3.14.3/Prefect3.9.6.
Linux fixture evidence:44 orchestration PASS, Gold127 PASS/2 Windows-only skips/1
strict historical Windows-runtime rejection independently explained. This rejection
was not waived and no old manifest was rewritten.

G5.5: genuine seven-CSV Bronze, full Silver and full Gold on Azure. Completed stages
were retained across fail-stop recoveries; this is a lineage-linked segmented E2E,
not a claim of one uninterrupted flow. Seven CSV checksum, 10,900,970 B/S rows,
39,605,099 clicks, 28,785 student keys, 10,894,378 HMAC rows/mismatch0; Silver244
quality rules/schema/GX. Gold14 models/110 exact tests, activity8,459,320,
enrollment32,593, preserved source activity10,655,280, eligible clicks37,342,849,
marts817/8613. Independent KPI difference0, absolute tolerance1e-9, course/week and
course/week/activity-type grains. Local/Linux logical counts/clicks agree via the
checksum-pinned accepted Local manifest; Linux acceptance remains independent.

G5.5 canonical B/S/G manifests, pointer ETAGs, CAS/readback and lineage were verified.
The exact-two-key Bronze IAM exception was disabled and made deny-only after Bronze.
Six pre-existing identities and11 policies retained their permissions. Auxiliary
Silver report retained its original failed-upload flag and bytes, then was delivered
immutably with a separate receipt. No quality result was fabricated.

G5.6: Cloud runs `06b195a9-996f-7241-8000-5b68df3def6e` and
`06b195cd-4ba6-7793-8000-9b63e1d99f1b`, each Completed with three Completed tasks,
Cloud duration13.103905s and9.177345s. Same reuse key/3 receipt hashes, offline stopped-
runner queue, Cloud request idempotency, unchanged published objects/pointers/ETags/
manifests/full-build receipts and protected inputs. The first valid run was reconciled,
not reexecuted after controller task-observation failure. Deployment paused/runner
stopped. Reuse is not a new full build. Existing relevant retry/error/timeout/lock tests
were reused; no destructive in-flight VM/NSG outage injection was performed.

Full-build Gold flow17m54s; Silver processing105.092s. Gold segment5s sampled cgroup
memory10.280GiB, anonymous1.674GiB (not summed RSS), spill6.547GiB, disk increment
9.593GiB. The total CSV-to-publication continuous disk peak/comparable wall time was
not measured. Silver resource monitor unavailable: zeros do not mean zero RAM.

G5.6 rerun/reconciliation scope37.801s host, CPU21.221219s;2s samples cgroup peak
7340826624bytes, anonymous668069888bytes, disk increment61440bytes. This scope
includes runner/reconciliation overhead and is not equivalent to the Cloud flow
duration. Warm/unspecified cache, short peaks may be missed. End free229.990GiB.

Actual Azure cost unavailable because retained CostManagement query returned429;
not zero.20–25USD was a target estimate, not recorded consumption; initial199.99USD
credit confirmation is historical, not current credit. Spending Limit On; approved
Auto Shutdown02:00UTC+7 retained. No new paid pool/resource or subscription upgrade.

Machine-readable dataset versions, manifest SHA256, ETags, lineage, Cloud runs and
measurements: [reports/orchestration/g5_acceptance.json](../reports/orchestration/g5_acceptance.json).
Full private checkpoints/logs remain outside Git. Git commit/tag/clone/secret/index/
remote gates are separate G5.7 evidence. Do not infer completed Git release from
runtime acceptance alone. No G6/Superset deployment or resource deletion occurs.
