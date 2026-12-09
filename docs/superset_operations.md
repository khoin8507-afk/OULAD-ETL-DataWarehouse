# Superset deployment, access and reproduction

## Accepted deployment

Use the existing Azure VM and Data Disk. Superset 6.1.0 runs in a separate container with Python 3.10.21, SQLAlchemy 1.4.54, DuckDB 1.5.4, duckdb-engine 0.17.0 and psycopg2-binary 2.9.11. Metadata is PostgreSQL 16.16; Docker Compose 5.5.1 is installed in a G6-scoped Docker configuration directory. Exact image references and observed package inventory are in `superset/deployment/`.

Superset has a 4 GiB/2 CPU container cap; PostgreSQL has 1 GiB/0.5 CPU. These caps are not measured usage. Both run non-root with dropped capabilities, no-new-privileges, read-only root filesystems and separate writable metadata/home locations. Only the G6 internal Docker network connects them. It is not attached to ETL or MinIO networks. PostgreSQL has no host port. Superset's requested loopback port publication is ineffective on the accepted internal bridge; the verified access route is SSH forwarding directly to the private Superset container IP. Do not alter NSG, Docker networking or expose port 8088 to fix that condition.

Compose uses external `private/pg-password` and `private/web.json`; the latter binds the persistent Superset SECRET_KEY and PostgreSQL password. The Superset login is a separate private file. Preserve these existing values and their owner-only permissions. No HMAC, registry, S3 role credentials or Prefect API key is mounted into Superset. Do not run `down -v`, rotate secrets or initialize an existing metadata database as a recovery shortcut.

The Dockerfile must be built with the immutable Superset base reference and exact `EXPECTED_PYTHON=3.10.21` from `versions.json`. It adds only the three pinned driver packages with `--no-deps`, compares the base inventory and runs `pip check` plus a synthetic dialect check. Driver versions and observed inventory are pinned; wheel hashes and bit-for-bit reproducibility of a newly built Docker image are not claimed. Reuse the accepted built image on the current VM; no pull/build is required to resume dashboard work.

## Verified Gold serving boundary

Resolve Gold from the published pointer, verify pointer/manifest SHA-256, B/S/G lineage and the artifact identity, then hash the separate serving copy before mounting it. The accepted serving file is 460,861,440 bytes with SHA-256 `67105ae6c838849937aca466e3208bd8fd57250de702c7a62f125fb16659f591`. It belongs to dataset version `c5c9eb3e7b93645abb99eb6e147d4185b36f6b6f41c538011f13ef52d8f3b8fc`.

Superset mounts `/warehouse` read-only and uses a DuckDB connection with `read_only=True`; DML/CTAS/CVAS/upload are disabled. Never connect to a pipeline database that is being written. Snapshot refresh requires a separately verified immutable version and an approved serving transition; it is not part of opening the dashboard. Do not rebuild Medallion or activate the disabled Bronze exception identity.

## SSH tunnel

Verify the existing VM is running, current client IP matches the approved /32 SSH rule and the existing Superset container is healthy. Obtain its private IP with a read-only `docker inspect oulad-g6-superset`; confirm that it belongs to the dedicated internal G6 network. The current verified target was 172.19.0.3:8088, but do not assume an address after container recreation.

```powershell
ssh -N -i '<existing-SSH-key>' -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile='<verified-known_hosts>' -o ExitOnForwardFailure=yes -L '127.0.0.1:18088:<verified-private-container-IP>:8088' '<existing-VM-user>@<verified-VM-IP>'
```

Enter the existing SSH passphrase only at its prompt. Visit <http://127.0.0.1:18088/superset/dashboard/oulad-learning-analytics/> and use the private Superset login. The HTTP segment is inside the encrypted localhost SSH tunnel; it is not a public endpoint. Keep the tunnel process alive while using the UI. Do not replace a live listener automatically or bypass a host-key mismatch.

Azure Auto Shutdown remains 02:00 UTC+7. Do not change it automatically. If the VM is deallocated, start it through the approved operational procedure, verify mount/container state, then recreate only the necessary tunnel. Dashboard access does not require HMAC/Prefect secret recovery or a pipeline run. Never restart the VM or MinIO to troubleshoot a Dashboard page.

## KPI scope and filters

Two physical views are registered: `gold.kpi_weekly_engagement` (817 rows) and `gold.kpi_weekly_resource` (8,613 rows), covering 22 offerings and 37,342,849 eligible clicks. The formulas and exact SQL guard are recorded in `superset/kpi-sql-contract.json`.

C is additive. A, E, D and A/E, C/A, D/A are interpreted at one course/presentation/week grain only. Non-additive cards return NULL for multiple grains or an empty selection. The scope chart instructs the user to select exactly one module, presentation and relative week. A=0 remains zero, while a zero denominator returns NULL. Do not average rates or sum distinct-student counts across weeks/courses.

Module/presentation filters apply throughout. Relative week excludes the two trend charts by design, as their labels state. Resource type applies only to the resource bar/table; the percentage denominator is the all-type C for that same offering/week, even when one type is filtered. Resource percentages remain separated by offering/week/type. Weeks are numeric relative weeks, not invented calendar dates. Default selection is AAA / 2013J / week 1.

## Bootstrap and isolated reproduction

The bootstrap uses validated REST endpoints and requires a private login-file path and an external evidence directory. It updates only owned objects with fixed UUIDs and the fixed dashboard slug. It does not edit PostgreSQL tables directly, create the physical Gold datasets or bypass a quality gate. Export/import uses official Superset commands/APIs.

For reproduction, initialize fresh metadata separate from the accepted PostgreSQL database, mount the same verified snapshot read-only and import the export bundle. Apply bootstrap twice and confirm inventory remains 1 database, 2 datasets, 11 charts and 1 dashboard with stable IDs. Query the seven KPIs at a representative grain and export again. G6.4 uses a temporary SQLite metadata database in a network-disabled container with the existing image, 1 CPU/1 GiB and no swap allowance beyond its memory cap. SQLite is an offline acceptance fixture, not the production metadata recommendation.

A Superset-only restart test must first confirm no active acceptance query, adequate time before shutdown, healthy PostgreSQL and a stable metadata digest. Restart only `oulad-g6-superset`; preserve its image, mounts and private IP. Verify health and an identical digest of dashboard/chart/dataset definitions afterwards. Confirm PostgreSQL/ETL/MinIO identities, PIDs and start times stayed unchanged. A failed check stops at its evidence checkpoint; no automatic reset, import over production, rollback or pipeline retry.

No load-capacity SLA, public hosting, additional viewer-role design, G7 work or new paid Azure service is included in this release.
