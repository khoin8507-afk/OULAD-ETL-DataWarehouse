"""Lossless OULAD CSV-to-Parquet Bronze extraction and read-back validation."""
import csv
import hashlib
import json

import duckdb

from scripts.profile_oulad import SCHEMA, checksum, snapshot


CONTRACT = "oulad-bronze-v1"
CSV_OPTIONS = (
    "header=true, all_varchar=true, delim=',', quote='\"', escape='\"', "
    "parallel=false, strict_mode=true, ignore_errors=false, null_padding=false, "
    "nullstr='', allow_quoted_nulls=true"
)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def fingerprint(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def source_identity(raw, expected):
    actual = snapshot(raw)
    if set(actual) != set(SCHEMA) or set(expected) != set(SCHEMA):
        raise ValueError("Expected all seven OULAD tables")
    for name in SCHEMA:
        if (actual[name]["sha256"] != expected[name]["sha256"]
                or actual[name]["bytes"] != expected[name]["bytes"]):
            raise ValueError(f"Source checksum/size does not match the verified profile: {name}")
        with (raw / f"{name}.csv").open(encoding="utf-8-sig", newline="") as stream:
            if next(csv.reader(stream, strict=True), []) != SCHEMA[name][0].split():
                raise ValueError(f"Unexpected CSV header: {name}")
    identity = {f"{name}.csv": actual[name]["sha256"] for name in sorted(actual)}
    return actual, fingerprint(identity)


def open_source(db, path, digest, columns):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if next(csv.reader(stream, strict=True), []) != columns:
            raise ValueError("Unexpected CSV header")
    # Values are SQL literals; headers have already been matched to the fixed registry.
    literal = str(path).replace("'", "''")
    db.execute(f"""CREATE OR REPLACE VIEW source AS
        SELECT * EXCLUDE (ordinality), ordinality AS source_row_number,
               '{digest}'::VARCHAR AS source_sha256
        FROM read_csv('{literal}', {CSV_OPTIONS}) WITH ORDINALITY""")


def convert_table(db, path, target, digest, columns):
    open_source(db, path, digest, columns)
    db.execute("COPY source TO ? (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 122880)",
               [str(target)])


def verify_table(db, csv_path, parquet_path, digest, columns, expected_rows, clicks=False,
                 expected_nulls=None):
    open_source(db, csv_path, digest, columns)
    db.read_parquet(str(parquet_path)).create_view("stored", replace=True)
    schema = db.execute("DESCRIBE stored").fetchall()
    expected_schema = [(c, "VARCHAR") for c in columns] + [
        ("source_row_number", "BIGINT"), ("source_sha256", "VARCHAR")]
    if [(r[0], r[1]) for r in schema] != expected_schema:
        raise ValueError("Parquet schema differs from the Bronze contract")
    source_rows = db.execute("SELECT count(*) FROM source").fetchone()[0]
    stored_rows = db.execute("SELECT count(*) FROM stored").fetchone()[0]
    if source_rows != expected_rows or stored_rows != expected_rows:
        raise ValueError("Source/Parquet row count differs from the verified profile")
    differences = " OR ".join(f's."{c}" IS DISTINCT FROM p."{c}"'
                              for c in [*columns, "source_sha256"])
    mismatches = db.execute(f"""SELECT count(*) FROM source s FULL OUTER JOIN stored p
        USING (source_row_number)
        WHERE s.source_row_number IS NULL OR p.source_row_number IS NULL OR {differences}
    """).fetchone()[0]
    if mismatches:
        raise ValueError("CSV/Parquet values or row identity differ")
    nulls = db.execute("SELECT " + ", ".join(
        f'count(*) FILTER (WHERE "{c}" IS NULL)' for c in columns) + " FROM stored").fetchone()
    if expected_nulls is not None and dict(zip(columns, nulls)) != expected_nulls:
        raise ValueError("Parquet NULL counts differ from the verified source profile")
    click_sum = None
    if clicks:
        click_sum = db.execute("SELECT sum(try_cast(sum_click AS HUGEINT)) FROM stored").fetchone()[0]
    return {"rows": stored_rows, "schema": [{"name": c, "type": t} for c, t in expected_schema],
            "null_counts": dict(zip(columns, nulls)), "sum_click": click_sum,
            "mismatched_rows": mismatches, "equivalent_to_source": True}


def processing_spec():
    return {"contract": CONTRACT, "duckdb": duckdb.__version__, "csv": CSV_OPTIONS,
            "parquet": "ZSTD/row_group_size=122880",
            "columns": {n: s[0].split() for n, s in SCHEMA.items()}}
