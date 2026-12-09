# OULAD Learning Analytics Dashboard

Superset 6.1.0 serves the accepted immutable Gold DuckDB snapshot. The two datasets, eleven charts and four native filters implement seven KPIs without summing distinct-student counts across offerings or weeks. See [operations and reproduction](../docs/superset_operations.md) and [G6 acceptance](../docs/g6_acceptance.md).

Run the standard-library bootstrap from the repository checkout, using the existing authenticated localhost SSH tunnel and a private login file outside Git:

```powershell
python -B superset/bootstrap.py --url http://127.0.0.1:18088 --login-file '<external-private-directory>\superset-login.private.json' --output '<external-private-directory>\bootstrap-evidence'
```

The login file has `username` and `password` fields. Never put their values in shell arguments, logs or Git. The client rejects non-localhost URLs and embedded URL credentials. Bootstrap expects the two accepted physical KPI datasets to exist, maps them by schema/name rather than installation-specific numeric IDs, and upserts managed objects using deterministic UUIDs. Unowned collisions stop rather than overwrite.

The official export is [exports/oulad-learning-analytics.zip](exports/oulad-learning-analytics.zip). Import through Superset's official import UI/API or `superset import-dashboards -p <bundle.zip> -u <owner>`, targeting separately initialized metadata for a reproduction test. Imported database URI references `/warehouse/releases/<accepted-version>/dimensions.duckdb`; mount that exact verified snapshot read-only. Do not import into unrelated production metadata with overwrite enabled.

`deployment/` contains the reviewed Compose/config/Dockerfile source, immutable image references, driver pins and observed runtime package inventory. These files describe a dedicated G6 stack and are not an instruction to reinstall the accepted running stack. Metadata PostgreSQL and private secrets are persistent outside this repository. No ETL dependency lock is changed.

Local release checks require no live Superset, raw data or credentials:

```powershell
python -B -m unittest discover -s tests/superset -v
python -B superset/bootstrap.py --help
```
