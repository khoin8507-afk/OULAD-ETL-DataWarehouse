# Azure Linux runtime and operational runbook

## Preflight and isolation

Resume accepted checkpoints; never replay bootstrap installers blindly. Check only
VM running state, approved SSH host key and client /32, Data Disk UUID/mount, free
space, MinIO health and private secrets/profile presence. Preserve Spending Limit On.
Auto Shutdown is02:00 Vietnam/UTC+7 (19:00UTC); reserve4h for an operation that requires
that margin. Request a decision rather than silently changing shutdown/resources.
No MinIO API/Console host ports. No Work Pool, Serverless or automatic schedule.

Bulk artifacts, virtualenvs, Docker root, MinIO data, cache and spill are on
`/srv/oulad-data` (ext4 nosuid,nodev), distinct from OS disk. Do not format, repair
fstab, increase budgets, restart Docker/MinIO/VM or prune/delete evidence to pass a gate.

## Private state and restart recovery

Runtime user UID/GID10001; dependency roles separated. Admin credentials are never
passed to ETL, argv, logs or Prefect. Private config/files are owner-only (0600) and
directories0700. Set umask077 in the actual creating process: a host umask does not
propagate into `docker exec`. Validate using the consuming interpreter before any
Cloud registration or run. Do not relax an existing private-file guard.

HMACv1 ACTIVE, immutable registry binding and current profile were restored from
approved encrypted backups into unswapped private tmpfs. Shutdown/reboot loses them.
Use approved backup restore with user-entered hidden passphrases, verify registry
sequence/binding and pseudonym cases, then authenticate/check the intended workspace.
Never regenerate v1, rotate, copy production credentials or reuse missing RAM state.

## Reuse-only operation

Pin accepted current B/S/G pointers/manifest hashes/ETags in a NEW config, use accepted
Linux Gold workspace and frozen producer, separate run namespace and reuse key.
Register the correct guarded reuse entrypoint/version before dispatch. The existing
Azure deployment may retain a previous full-build-only entrypoint: unpausing it does
not turn it into a verification flow. Check deployment owner, no schedules and no pool.

Before/after compare pointer bytes/ETags, manifest/checksum/object metadata, protected
inputs and original full-build receipt hashes. A first reuse run creates three NEW
operational receipts; same-key rerun must keep those exact hashes. Expected new files
are only private attempts, supervision metadata and Cloud/local run-binding receipts.
Offline queue means no runner executes until recovery. Cloud request idempotency
(same idempotency key returns same Run ID) is distinct from an application same-key
rerun (new Run ID revalidates unchanged artifacts).

On failure preserve private logs, process IDs/start ticks, Cloud states and checkpoints.
Reconcile already-created runs/objects before retry. Stop only owned controller/runner
process trees; pause deployment. Never infer “no publication” from an outer failed
checkpoint if stage journals show CAS already occurred. Do not automatically rollback.

## Quality and publication

Metric Registry, schema, HMAC and all110 exact dbt warehouse tests are mandatory.
A Silver auxiliary upload transport failure does not rewrite its quality result:
preserve the original report bytes/failed-upload flag and append an immutable delivery
receipt. Candidate quality writes require IfNoneMatch=* to honor the input adapter.
Historical manifests and receipts remain immutable. Windows acceptance cannot certify
Linux. Source export without .git requires an external reviewed provenance hash.

Publish only with application approval bound to exact acceptance, desired manifest,
previous pointer and ETag. Check existing immutable objects before writing and reuse
only identical bytes. No unconditional PUT fallback. Failed/ambiguous CAS requires
read-only reconciliation. Ordinary identities cannot publish Bronze; never reactivate
the disabled one-off exact-key identity. Existing runtime IAM is unchanged.

## Measurements and costs

Report warm/cold cache, measured stage scope and sampling interval. RSS, anonymous
memory and cgroup memory (includes page cache) are different. Sampled peaks are lower
bounds. Do not sum segmented runs into comparable E2E wall time. Recorded costs require
billing evidence/currency/date range; HTTP429 or empty/delayed billing is unavailable,
not zero. Estimated trial credit usage is not an invoice. Do not upgrade or add paid
resources to obtain a measurement. End with deployment paused and runner stopped.
