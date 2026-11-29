"""Read-only sensitivity analysis. Run from the repository root."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

import duckdb

from scripts.profile_oulad import SCHEMA, register, snapshot


KEY = "code_module, code_presentation, id_student, id_site, date"


def inspect_course_end(db):
    """Reconcile disjoint source buckets and inspect the last relative day."""
    db.execute("""CREATE TEMP VIEW click_scope AS
        SELECT a.*, c.module_presentation_length, r.date_registration, r.date_unregistration,
            CASE WHEN a.date < 0 THEN 'before_course'
                 WHEN a.date > c.module_presentation_length THEN 'after_course'
                 WHEN r.date_registration IS NULL THEN 'unknown_registration'
                 WHEN a.date < r.date_registration THEN 'before_registration'
                 WHEN a.date >= r.date_unregistration THEN 'on_or_after_withdrawal'
                 WHEN a.sum_click IS NULL OR a.sum_click <= 0 THEN 'invalid_click'
                 ELSE 'eligible' END scope_reason
        FROM studentVle a
        JOIN courses c USING (code_module, code_presentation)
        JOIN studentRegistration r USING (code_module, code_presentation, id_student)""")
    ledger = [dict(zip(("reason", "rows", "clicks"), row)) for row in db.execute("""
        SELECT scope_reason, count(*), sum(sum_click) FROM click_scope GROUP BY 1 ORDER BY 1
    """).fetchall()]
    baseline = db.execute("SELECT count(*), sum(sum_click) FROM studentVle").fetchone()
    assert baseline == (sum(r["rows"] for r in ledger), sum(r["clicks"] for r in ledger))
    at_end = [dict(zip(("code_module", "code_presentation", "length", "rows",
                       "clicks", "eligible_rows", "eligible_clicks", "active_students"), row))
              for row in db.execute("""SELECT code_module, code_presentation,
                  module_presentation_length, count(*), sum(sum_click),
                  count(*) FILTER (WHERE scope_reason = 'eligible'),
                  coalesce(sum(sum_click) FILTER (WHERE scope_reason = 'eligible'), 0),
                  count(DISTINCT id_student) FILTER (WHERE scope_reason = 'eligible')
                  FROM click_scope WHERE date = module_presentation_length
                  GROUP BY 1,2,3 ORDER BY 1,2""").fetchall()]
    return {"source_scope_ledger": ledger, "at_course_length": at_end,
            "inclusive_end_eligible_clicks": sum(r["clicks"] for r in ledger if r["reason"] == "eligible"),
            "lost_eligible_clicks_if_end_exclusive": sum(r["eligible_clicks"] for r in at_end)}


def analyze(db):
    db.execute(f"""CREATE TEMP TABLE exact_groups AS
        SELECT {KEY}, sum_click, count(*) multiplicity
        FROM studentVle GROUP BY {KEY}, sum_click""")
    db.execute(f"""CREATE TEMP TABLE business_groups AS
        SELECT {KEY}, sum(multiplicity)::BIGINT source_rows, count(*) click_values,
               sum(sum_click * multiplicity)::HUGEINT raw_clicks,
               sum(sum_click)::HUGEINT distinct_clicks
        FROM exact_groups GROUP BY {KEY}""")
    keys = dict(zip(
        ("source_rows", "business_groups", "groups_with_multiple_rows",
         "groups_with_multiple_click_values", "exact_duplicate_excess",
         "key_duplicate_excess", "raw_clicks", "distinct_clicks"),
        db.execute("""SELECT sum(source_rows), count(*),
            count(*) FILTER (WHERE source_rows > 1),
            count(*) FILTER (WHERE click_values > 1),
            sum(source_rows - click_values), sum(source_rows - 1),
            sum(raw_clicks), sum(distinct_clicks) FROM business_groups""").fetchone()
    ))
    keys["exact_duplicate_groups"] = db.execute(
        "SELECT count(*) FROM exact_groups WHERE multiplicity > 1").fetchone()[0]
    keys["rows_in_exact_duplicate_groups"] = db.execute(
        "SELECT coalesce(sum(multiplicity),0) FROM exact_groups WHERE multiplicity > 1").fetchone()[0]
    variants = {
        "keep": "SELECT *, source_rows output_rows, raw_clicks clicks FROM business_groups",
        "distinct": "SELECT *, click_values output_rows, distinct_clicks clicks FROM business_groups",
        "sum_by_key": "SELECT *, 1 output_rows, raw_clicks clicks FROM business_groups",
    }
    results = {}
    for name, sql in variants.items():
        # This daily grouping preserves participant/day membership for every option.
        db.execute(f"""CREATE TEMP TABLE daily_{name} AS
            SELECT code_module, code_presentation, id_student, date,
                   sum(output_rows)::BIGINT output_rows, sum(clicks)::HUGEINT clicks
            FROM ({sql}) GROUP BY code_module, code_presentation, id_student, date""")
        rows = db.execute(f"""SELECT code_module, code_presentation,
            floor(date / 7.0)::INTEGER week_index, sum(output_rows)::BIGINT output_rows,
            sum(clicks)::HUGEINT clicks, count(DISTINCT id_student) active_students,
            count(*) active_student_days FROM daily_{name}
            GROUP BY code_module, code_presentation, week_index ORDER BY ALL""").fetchall()
        results[name] = {
            "rows": sum(r[3] for r in rows), "clicks": sum(r[4] for r in rows),
            "weekly": [dict(zip(("code_module", "code_presentation", "week_index", "rows",
                                "clicks", "active_students", "active_student_days"), r)) for r in rows],
        }
    assert results["keep"]["rows"] - results["distinct"]["rows"] == keys["exact_duplicate_excess"]
    assert results["keep"]["rows"] - results["sum_by_key"]["rows"] == keys["key_duplicate_excess"]
    assert results["keep"]["clicks"] == results["sum_by_key"]["clicks"]
    for a, b, c in zip(*(results[n]["weekly"] for n in variants)):
        assert (a["code_module"], a["code_presentation"], a["week_index"]) == (
            b["code_module"], b["code_presentation"], b["week_index"])
        assert a["active_students"] == b["active_students"] == c["active_students"]
        assert a["active_student_days"] == b["active_student_days"] == c["active_student_days"]
        assert a["clicks"] == c["clicks"]
    return {"group_statistics": keys, "options": results}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("reports/student_vle_analysis/analysis.json"))
    args = parser.parse_args()
    raw = Path("data/raw").resolve()
    if args.output.resolve().is_relative_to(raw):
        parser.error("Output must be outside data/raw")
    before = snapshot(raw)
    if len(before) != len(SCHEMA):
        parser.error("All seven source CSV files are required")
    temp = Path(".cache") / f"sensitivity-{uuid4().hex}"
    temp.mkdir(parents=True)
    try:
        with duckdb.connect(config={"memory_limit": "768MB", "threads": 2,
                                    "temp_directory": str(temp),
                                    "preserve_insertion_order": False}) as db:
            register(db, raw)
            # Independent SQL count/sum will reconcile the group-derived totals.
            baseline = db.execute("SELECT count(*), sum(sum_click) FROM studentVle").fetchone()
            result = analyze(db)
            assert baseline == (result["options"]["keep"]["rows"], result["options"]["keep"]["clicks"])
            result["sources"] = before
            result["environment"] = {"duckdb": duckdb.__version__, "buffer_limit": "768MB", "threads": 2}
            result["resource_clicks"] = [
                dict(zip(("activity_type", "keep_clicks", "distinct_clicks"), r))
                for r in db.execute("""SELECT v.activity_type, sum(b.raw_clicks),
                    sum(b.distinct_clicks) FROM business_groups b
                    JOIN vle v USING (code_module, code_presentation, id_site)
                    GROUP BY v.activity_type ORDER BY v.activity_type""").fetchall()
            ]
            assert sum(r["keep_clicks"] for r in result["resource_clicks"]) == baseline[1]
            assert sum(r["distinct_clicks"] for r in result["resource_clicks"]) == result["options"]["distinct"]["clicks"]
            # Only public categorical domains and aggregate counts are exported.
            result["domains"] = {}
            for table, column in (("studentInfo", "gender"), ("studentInfo", "region"),
                                  ("studentInfo", "highest_education"), ("studentInfo", "imd_band"),
                                  ("studentInfo", "age_band"), ("studentInfo", "disability"),
                                  ("vle", "activity_type")):
                result["domains"][f"{table}.{column}"] = [
                    r[0] for r in db.execute(
                        f"SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL ORDER BY 1").fetchall()]
            result["single_id_unique"] = {
                f"{table}.{column}": db.execute(
                    f"SELECT count(*) = count(DISTINCT {column}) FROM {table}").fetchone()[0]
                for table, column in (("vle", "id_site"), ("studentInfo", "id_student"))
            }
            result["course_end_boundary"] = inspect_course_end(db)
            # Last-day inclusion is measured separately; withdrawal day stays excluded.
            db.execute("""CREATE TEMP TABLE eligible_days AS
                SELECT r.code_module, r.code_presentation, r.id_student, d.date,
                       floor(d.date / 7.0)::INTEGER week_index
                FROM studentRegistration r JOIN courses c USING (code_module, code_presentation)
                CROSS JOIN LATERAL range(0, c.module_presentation_length + 1) d(date)
                WHERE r.date_registration IS NOT NULL
                  AND d.date >= r.date_registration
                  AND (r.date_unregistration IS NULL OR d.date < r.date_unregistration)""")
            db.execute("""CREATE TEMP TABLE population AS
                SELECT code_module, code_presentation, week_index,
                       count(DISTINCT id_student) eligible_students
                FROM eligible_days GROUP BY ALL""")
            result["eligible_weekly_kpis"] = {}
            for name in ("keep", "distinct", "sum_by_key"):
                result["eligible_weekly_kpis"][name] = [
                    dict(zip(("code_module", "code_presentation", "week_index", "eligible_students",
                              "clicks", "active_students", "active_student_days",
                              "inactive_students"), row))
                    for row in db.execute(f"""WITH activity AS (
                        SELECT e.code_module, e.code_presentation, e.week_index,
                               sum(a.clicks) clicks, count(DISTINCT e.id_student) active_students,
                               count(*) active_student_days
                        FROM eligible_days e JOIN daily_{name} a
                          USING (code_module, code_presentation, id_student, date)
                        WHERE a.clicks > 0
                        GROUP BY ALL)
                        SELECT p.*, coalesce(a.clicks, 0), coalesce(a.active_students, 0),
                               coalesce(a.active_student_days, 0),
                               p.eligible_students - coalesce(a.active_students, 0)
                        FROM population p LEFT JOIN activity a
                          USING (code_module, code_presentation, week_index)
                        ORDER BY p.code_module, p.code_presentation, p.week_index""").fetchall()
                ]
            for a, b, c in zip(*result["eligible_weekly_kpis"].values()):
                for field in ("code_module", "code_presentation", "week_index", "eligible_students",
                              "active_students", "active_student_days", "inactive_students"):
                    assert a[field] == b[field] == c[field]
                assert a["clicks"] == c["clicks"]
    finally:
        if temp.is_dir() and not any(temp.iterdir()):
            temp.rmdir()
    if snapshot(raw) != before:
        raise RuntimeError("Source changed during analysis")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["group_statistics"], indent=2))


if __name__ == "__main__":
    main()
