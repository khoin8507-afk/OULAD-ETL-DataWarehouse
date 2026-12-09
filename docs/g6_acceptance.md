# G6_COMPLETE — verified final release

G6.4/G6.5 PASS accepted at commit `671feb0360910ee181e03f53b9971613b789792b`, annotated tag `v0.4.0-superset-dashboard`, remote, clean tree and final ACL gates PASS. The original acceptance narrative below describes the runtime/pre-release gate scope. The recorded G64 checkpoint remains historical; [effective release ledger](../reports/final_system/test_release_ledger.json) supersedes its pending G65 fields.

# G6 — Apache Superset Learning Analytics acceptance

G6.1–G6.4 PASS on 09/12/2026. The conditional G6.5 release target is annotated tag `v0.4.0-superset-dashboard`; release completion requires exact staging, secret scan, independent clone checks and remote commit/tag verification. This document does not substitute for those executed release gates. G7 is not started by this release.

| Stage | Accepted evidence |
|---|---|
| G6.1 | Existing Azure VM/Data Disk; isolated Docker stack; scoped Compose 5.5.1; pinned Superset 6.1.0/PostgreSQL 16.16; Python/dialect compatibility and runtime inventory |
| G6.2 | Read-only accepted Gold snapshot, manifest/lineage/serving SHA-256; 817 engagement rows, 8,613 resource rows, 22 offerings, 37,342,849 eligible clicks; authenticated localhost SSH tunnel |
| G6.3 | 2 datasets, 11 charts, 4 filters, 7 KPIs; 45 data/metadata checks; full mart-grain Decimal reconciliation with absolute tolerance 1e-9; 5 actual screenshots; official export without secrets |
| G6.4 | Accepted G6.3 checks reused; 21 additional operational assertions, 33 timed chart requests, 12 light-load requests at concurrency ≤2; fresh offline isolated metadata import/bootstrap/export; Superset-only restart persistence; final native Local/snapshot/pointer preservation; 4 final screenshots |

The seven KPIs are C, A, 100 A/E, C/A, D/A, C_type with 100 C_type/C, and E−A. Distinct-student counts and rates are not summed/averaged across offerings/weeks. Invalid non-additive scope returns NULL with an instruction to select exactly one offering/week. Zero denominators return NULL. Resource type is limited to resource charts and preserves the all-type denominator. Trend charts deliberately ignore the week filter and retain separate course/presentation series or explicit offering/week categories.

## Operational results

The 33 request measurements have median 0.283430 s, nearest-rank p95 0.353670 s, maximum 0.570812 s. Sequential eleven-query scope batches take 3.269, 3.167 and 3.606 s. The twelve-request light-load batch takes 2.735460 s; median/p95 are 0.346017/0.416163 s, with no failures. These are request wall times through SSH, bypassing chart cache; OS/DuckDB cache is uncontrolled. They are not cold-cache measurements, browser render p95, ETL E2E duration or a capacity SLA.

The actual UI was observed ready within 5.652 s for the default scope and 6.268 s after explicit multi-scope Apply. These are automation observation upper bounds. AAA+BBB / 2013J / weeks 1+10 displays C=151,749, matching a separate mart query; non-additive cards are NULL. See [API results](../reports/superset/api-operational-result.json), [UI observations](../reports/superset/browser-observation.json), [independent query](../reports/superset/multi-scope-independent.json) and [acceptance checkpoint](../reports/superset/g6_acceptance.json).

The isolated metadata test uses the accepted image, network none, 1 CPU/1 GiB and a fresh SQLite file; it does not use production PostgreSQL metadata or credentials. Two imports and two bootstrap runs retain 1 database, 2 datasets, 11 charts and 1 dashboard with stable IDs. Seven KPI queries and a round-trip official export pass. SQLite is an offline fixture only. Its stopped container and private logs are retained on the Data Disk.

One Superset-only restart preserved the canonical dashboard/chart/dataset definition digest. PostgreSQL, ETL and MinIO PIDs/start times/identities remained unchanged. Final read-only verification preserved the 460,861,440-byte serving snapshot, 13 Local protected files, Local pointers and Azure B/S/G pointer/ETag/lineage. Data Disk free space was 229.462 GiB. No Medallion run, IAM/NSG/HMAC change, new Azure resource, new paid service or ETL-lock change occurred.

## Final screenshots

- [Overview](../reports/superset/screenshots/01-final-overview.jpg)
- [Trend and participation](../reports/superset/screenshots/02-final-trend-participation.jpg)
- [Intensity and resource engagement](../reports/superset/screenshots/03-final-intensity-resources.jpg)
- [Explicit multi-grain guard](../reports/superset/screenshots/04-final-multi-grain.jpg)

These are actual 1920×1040 Windows Edge section captures at 75% zoom. The final CSS only compacts text panels; formulas and filter scope are unchanged. Superset Clear All has an observed intermediate state where query masks clear while default selections remain visible; use explicit selections and Apply before interpreting data. The stable multi-scope UI test follows that procedure.

## Release scope and limits

The release adds portable standard-library bootstrap, validated localhost API access, exact KPI SQL contract, Compose/config/Dockerfile sources, immutable base-image/version references, observed dependency inventory, a sanitized official export and five G6 boundary tests. The clone check repeats these five tests and one bootstrap CLI check; accepted heavy G5 suites are reused because their source/locks/data are unchanged. Driver version pins and observed runtime inventory are recorded; wheel hashes and bit-identical fresh Docker builds are not claimed.

Access, metadata persistence, snapshot verification, SSH tunnel and reproduction instructions are in [Superset operations](superset_operations.md). Official import/export behavior was checked against the [Superset 6.1.0 CLI implementation](https://github.com/apache/superset/blob/6.1.0/superset/cli/importexport.py). The existing authenticated admin and anonymous-denial boundary were tested; a separate viewer-role design, browser matrix, stress/cold-cache/load-capacity benchmark and disaster recovery on another VM were not performed. No actual-cost query is claimed for this phase; unchanged Azure resource inventory does not mean zero running cost.

GO G7 for planning after G6 release verification and user acceptance. Do not execute G7, delete resources or rebuild accepted data under this approval.
