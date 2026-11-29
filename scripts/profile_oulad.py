import argparse
import csv
import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import duckdb


COURSE = ("code_module", "code_presentation")
ENROL = (*COURSE, "id_student")
SITE = (*COURSE, "id_site")
SCHEMA = {
    "assessments": ("code_module code_presentation id_assessment assessment_type date weight",
                    ("id_assessment",)),
    "courses": ("code_module code_presentation module_presentation_length", COURSE),
    "studentAssessment": ("id_assessment id_student date_submitted is_banked score",
                          ("id_assessment", "id_student")),
    "studentInfo": ("code_module code_presentation id_student gender region highest_education "
                    "imd_band age_band num_of_prev_attempts studied_credits disability final_result", ENROL),
    "studentRegistration": ("code_module code_presentation id_student date_registration date_unregistration", ENROL),
    "studentVle": ("code_module code_presentation id_student id_site date sum_click",
                   (*ENROL, "id_site", "date")),
    "vle": ("id_site code_module code_presentation activity_type week_from week_to", SITE),
}
NUMERIC = dict.fromkeys(
    "id_assessment id_student id_site date module_presentation_length date_submitted "
    "is_banked num_of_prev_attempts studied_credits date_registration date_unregistration "
    "sum_click week_from week_to score".split(), "BIGINT"
)
NUMERIC["weight"] = "DECIMAL(18,6)"
PUBLICATION = "https://pmc.ncbi.nlm.nih.gov/articles/PMC5704676/#Sec5"

RELATIONS = [
    *((table, "courses", COURSE) for table in
      ("assessments", "studentInfo", "studentRegistration", "studentVle", "vle")),
    ("studentRegistration", "studentInfo", ENROL),
    ("studentInfo", "studentRegistration", ENROL),
    ("studentVle", "studentInfo", ENROL),
    ("studentVle", "studentRegistration", ENROL),
    ("studentVle", "vle", SITE),
    ("studentAssessment", "assessments", ("id_assessment",)),
]

# Rules use typed values. Missing and unparseable values are counted separately.
RULES = {
    "assessments": [
        ("assessment_type_domain", "assessment_type NOT IN ('TMA','CMA','Exam')", "FAIL"),
        ("weight_range", "weight NOT BETWEEN 0 AND 100", "FAIL"),
        ("negative_deadline", "date < 0", "REVIEW"),
    ],
    "courses": [("nonpositive_length", "module_presentation_length <= 0", "FAIL")],
    "studentAssessment": [
        ("banked_flag_domain", "is_banked NOT IN (0, 1)", "FAIL"),
        ("score_range", "score NOT BETWEEN 0 AND 100", "FAIL"),
        ("negative_submission_banked", "date_submitted < 0 AND is_banked = 1", "INFO"),
        ("negative_submission_not_banked", "date_submitted < 0 AND is_banked = 0", "REVIEW"),
    ],
    "studentInfo": [
        ("negative_previous_attempts", "num_of_prev_attempts < 0", "FAIL"),
        ("negative_credits", "studied_credits < 0", "FAIL"),
        ("final_result_domain", "final_result NOT IN ('Distinction','Pass','Fail','Withdrawn')", "FAIL"),
    ],
    "studentRegistration": [
        ("unregistration_before_registration", "date_unregistration < date_registration", "REVIEW"),
        ("registration_before_start", "date_registration < 0", "INFO"),
    ],
    "studentVle": [
        ("nonpositive_click", "sum_click <= 0", "FAIL"),
        ("activity_before_start", "date < 0", "INFO"),
    ],
    "vle": [
        ("incomplete_planned_weeks", "(week_from IS NULL) <> (week_to IS NULL)", "REVIEW"),
        ("planned_weeks_reversed", "week_from > week_to", "FAIL"),
        ("negative_planned_week", "week_from < 0 OR week_to < 0", "REVIEW"),
    ],
}


def count(db, source, predicate="true"):
    return db.execute(f"SELECT count(*) FROM {source} WHERE {predicate}").fetchone()[0]


def missing_key(columns):
    return " OR ".join(f"{column} IS NULL" for column in columns)


def duplicate_excess(db, source, columns):
    keys = ", ".join(columns)
    return db.execute(f"""
        SELECT coalesce(sum(n - 1), 0) FROM (
            SELECT count(*) n FROM {source} GROUP BY {keys} HAVING count(*) > 1
        )
    """).fetchone()[0]


def orphan_rows(db, child, parent, columns):
    nulls = missing_key(f"c.{column}" for column in columns)
    join = " AND ".join(f"p.{column} = c.{column}" for column in columns)
    return {
        "uncheckable_key_rows": count(db, f"{child} c", nulls),
        "orphan_rows": count(db, f"{child} c", f"NOT ({nulls}) AND NOT EXISTS "
                             f"(SELECT 1 FROM {parent} p WHERE {join})"),
    }


def typed(column):
    if column not in NUMERIC:
        return f"CASE WHEN trim({column}) <> '' THEN {column} END"
    pattern = r"[+-]?[0-9]+" if NUMERIC[column] == "BIGINT" else r"[+-]?[0-9]+(\.[0-9]{1,6})?"
    return (f"CASE WHEN regexp_full_match({column}, '{pattern}') "
            f"THEN try_cast({column} AS {NUMERIC[column]}) END")


def check(rule, n, severity="FAIL"):
    return {"rule": rule, "rows": n, "status": severity if n else "PASS"}


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def snapshot(raw):
    return {name: {"bytes": path.stat().st_size, "sha256": checksum(path)}
            for name in SCHEMA if (path := raw / f"{name}.csv").is_file()}


def register(db, raw):
    for name, (schema, _) in SCHEMA.items():
        path = raw / f"{name}.csv"
        with path.open(encoding="utf-8-sig", newline="") as stream:
            if next(csv.reader(stream, strict=True), []) != schema.split():
                raise ValueError(f"Header không khớp schema OULAD: {path.name}")
        # Paths are passed as SQL values and column names come only from SCHEMA.
        db.read_csv(str(path), header=True, delimiter=",", quotechar='"', escapechar='"',
                    all_varchar=True, strict_mode=True, ignore_errors=False).create_view(f"raw_{name}")
        fields = ", ".join(f"{typed(c)} AS {c}" for c in schema.split())
        db.execute(f"CREATE VIEW {name} AS SELECT {fields} FROM raw_{name}")


def missing_parts(db, table, column, total):
    if not total:
        return {}
    if (table, column) == ("assessments", "date"):
        # Raw NULL is required here to exclude parse errors from missing counts.
        expected = count(db, "raw_assessments", "date IS NULL AND assessment_type = 'Exam'")
        return {"expected": expected, "unexpected": total - expected}
    if (table, column) == ("studentRegistration", "date_unregistration"):
        join = " AND ".join(f"i.{k} = r.{k}" for k in ENROL)
        expected = count(
            db, "raw_studentRegistration r",
            f"r.date_unregistration IS NULL AND EXISTS (SELECT 1 FROM studentInfo i WHERE {join} "
            "AND i.final_result IN ('Pass','Fail','Distinction'))"
        )
        return {"expected": expected, "review": total - expected}
    if table == "vle" and column in ("week_from", "week_to"):
        expected = count(db, "raw_vle", "week_from IS NULL AND week_to IS NULL")
        return {"expected": expected, "review": total - expected}
    if (table, column) in (("studentInfo", "imd_band"), ("studentAssessment", "score")):
        return {"review": total}
    return {"unexpected": total}


def profile_table(db, name, file_info):
    schema, key = SCHEMA[name]
    columns = schema.split()
    raw = f"raw_{name}"
    fields = ["count(*)"]
    for c in columns:
        fields.append(f"count(*) FILTER (WHERE {c} IS NULL)")
        if c in NUMERIC:
            value = typed(c)
            fields.extend([f"count(*) FILTER (WHERE {c} IS NOT NULL AND {value} IS NULL)"])
            if not c.startswith("id_"):
                fields.extend([f"min({value})", f"max({value})"])
        else:
            fields.append(f"count(*) FILTER (WHERE {c} IS NOT NULL AND trim({c}) = '')")
    result = iter(db.execute(f"SELECT {', '.join(fields)} FROM {raw}").fetchone())
    rows = next(result)
    profile = {}
    checks = []
    for c in columns:
        nulls, invalid = next(result), next(result)
        parts = missing_parts(db, name, c, nulls)
        stat = {"type": NUMERIC.get(c, "VARCHAR"), "nulls": nulls,
                "invalid_type_or_blank": invalid, "missing_classification": parts}
        if c in NUMERIC and not c.startswith("id_"):
            lo, hi = next(result), next(result)
            stat.update(min=None if lo is None else str(lo), max=None if hi is None else str(hi))
        profile[c] = stat
        checks.append(check(f"{c}.type_or_blank", invalid))
        checks.append(check(f"{c}.unexpected_missing", parts.get("unexpected", 0)))
        if parts.get("review"):
            checks.append(check(f"{c}.missing_to_review", parts["review"], "REVIEW"))

    key_missing = count(db, name, missing_key(key))
    key_excess = duplicate_excess(db, f"(SELECT * FROM {name} WHERE NOT ({missing_key(key)}))", key)
    exact = duplicate_excess(db, raw, columns)
    checks.extend([check("candidate_key_missing_or_invalid", key_missing),
                   check("candidate_key_duplicate_excess", key_excess),
                   check("exact_duplicate_excess", exact)])
    for rule, predicate, severity in RULES[name]:
        checks.append(check(rule, count(db, name, predicate), severity))
    if name == "studentVle":
        checks.append(check("click_counts_disagree_within_key", count(db, f"""
            (SELECT 1 FROM studentVle WHERE NOT ({missing_key(key)})
             GROUP BY {', '.join(key)} HAVING min(sum_click) <> max(sum_click))
        """), "REVIEW"))
    return {**file_info, "rows": rows, "columns": len(columns), "candidate_key": key,
            "key_missing_or_invalid_rows": key_missing, "key_duplicate_excess": key_excess,
            "exact_duplicate_excess": exact, "column_profile": profile, "checks": checks}


def relationship_checks(db):
    results = []
    for child, parent, columns in RELATIONS:
        results.append({"child": child, "parent": parent, "key": columns,
                        **orphan_rows(db, child, parent, columns)})
    # A duplicated assessment ID cannot safely identify the offering.
    db.execute("""CREATE VIEW submission_offerings AS
        SELECT s.id_student, a.code_module, a.code_presentation
        FROM studentAssessment s LEFT JOIN (
            SELECT id_assessment, min(code_module) code_module, min(code_presentation) code_presentation
            FROM assessments WHERE id_assessment IS NOT NULL GROUP BY id_assessment HAVING count(*) = 1
        ) a USING (id_assessment)""")
    results.append({"child": "studentAssessment", "parent": "studentInfo", "key": ENROL,
                    "via": "assessments.id_assessment",
                    **orphan_rows(db, "submission_offerings", "studentInfo", ENROL)})
    return [{"status": "FAIL" if r["orphan_rows"] or r["uncheckable_key_rows"] else "PASS", **r}
            for r in results]


def cross_checks(db):
    results = []
    for table, field in (("assessments", "date"), ("studentVle", "date"),
                         ("studentRegistration", "date_registration"),
                         ("studentRegistration", "date_unregistration")):
        join = " AND ".join(f"c.{k} = t.{k}" for k in COURSE)
        rows = count(db, f"{table} t", f"EXISTS (SELECT 1 FROM courses c WHERE {join} "
                     f"AND t.{field} > c.module_presentation_length)")
        results.append(check(f"{table}.{field}_after_course_length", rows, "REVIEW"))
    rows = count(db, "studentAssessment s", """EXISTS (
        SELECT 1 FROM assessments a JOIN courses c USING (code_module, code_presentation)
        WHERE a.id_assessment = s.id_assessment AND s.date_submitted > c.module_presentation_length
    )""")
    results.append(check("studentAssessment.submitted_after_course_length", rows, "REVIEW"))
    join = " AND ".join(f"i.{k} = r.{k}" for k in ENROL)
    for rule, predicate in (
        ("withdrawn_without_unregistration", "i.final_result = 'Withdrawn' AND r.date_unregistration IS NULL"),
        ("nonwithdrawn_with_unregistration", "i.final_result IN ('Pass','Fail','Distinction') AND r.date_unregistration IS NOT NULL"),
    ):
        results.append(check(rule, count(db, "studentRegistration r",
                                         f"EXISTS (SELECT 1 FROM studentInfo i WHERE {join} AND {predicate})"),
                             "REVIEW"))
    return results

def write_reports(output, tables, relations, cross, runtime):
    output.mkdir(parents=True, exist_ok=True)
    payload = {"tables": tables, "relationships": relations, "cross_table_checks": cross}
    (output / "data_profile.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    with (output / "data_profile.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["table", "rows", "columns", "bytes", "sha256", "candidate_key",
                         "key_missing_or_invalid_rows", "key_duplicate_excess", "exact_duplicate_excess",
                         "column", "type", "nulls", "expected_missing", "review_missing",
                         "unexpected_missing", "invalid_type_or_blank", "min", "max"])
        for table, summary in tables.items():
            for column, stat in summary["column_profile"].items():
                parts = stat["missing_classification"]
                writer.writerow([
                    table, summary["rows"], summary["columns"], summary["bytes"], summary["sha256"],
                    "+".join(summary["candidate_key"]), summary["key_missing_or_invalid_rows"],
                    summary["key_duplicate_excess"], summary["exact_duplicate_excess"], column,
                    stat["type"], stat["nulls"], parts.get("expected", 0), parts.get("review", 0),
                    parts.get("unexpected", 0), stat["invalid_type_or_blank"], stat.get("min"), stat.get("max"),
                ])
    (output / "source_checksums.sha256").write_text(
        "".join(f"{summary['sha256']}  {name}.csv\n" for name, summary in tables.items()),
        encoding="utf-8", newline="\n")
    lines = [
        "# Báo cáo kiểm định dữ liệu nguồn OULAD", "",
        f"Nguồn quy tắc: [Kuzilek và cộng sự, mục Data Records và Hình 4]({PUBLICATION}).",
        "", "## Kết quả theo bảng", "",
        "| Bảng | Dòng | Cột | Byte | Khóa ứng viên (theo mức chi tiết) | Thiếu/sai khóa | Dòng dư trùng khóa | Dòng dư trùng toàn dòng |",
        "|---|---:|---:|---:|---|---:|---:|---:|",
    ]
    for name, s in tables.items():
        key = ", ".join(s["candidate_key"])
        lines.append(f"| {name} | {s['rows']} | {s['columns']} | {s['bytes']} | {key} | "
                     f"{s['key_missing_or_invalid_rows']} | {s['key_duplicate_excess']} | {s['exact_duplicate_excess']} |")
    lines.extend([
        "", "Số dòng dư là tổng (kích thước nhóm − 1). Trùng toàn dòng so sánh giá trị CSV đã đọc, "
        "trùng khóa so sánh giá trị có kiểu trên khóa đủ thành phần.",
        "Khóa ứng viên thất bại không được dùng làm khóa chính trong ETL.",
        "", "## Giá trị thiếu", "",
        "| Bảng.cột | NULL | Theo ngữ nghĩa | Cần xem xét | Không mong đợi |",
        "|---|---:|---:|---:|---:|",
    ])
    for name, s in tables.items():
        for column, stat in s["column_profile"].items():
            if stat["nulls"]:
                parts = stat["missing_classification"]
                lines.append(f"| {name}.{column} | {stat['nulls']} | {parts.get('expected', 0)} | "
                             f"{parts.get('review', 0)} | {parts.get('unexpected', 0)} |")
    lines.extend([
        "", "Ngày thi thiếu ở loại Exam được tài liệu giải thích. Ngày hủy trống với kết quả "
        "Pass, Fail hoặc Distinction phù hợp ngữ nghĩa. Cặp tuần cùng trống được giữ như lịch dự kiến "
        "chưa được ghi. IMD và điểm thiếu cần được giữ riêng để đánh giá ảnh hưởng. Điểm trống trên dòng "
        "đã tồn tại khác với việc không có dòng nộp bài. Ô CSV rỗng được đọc là NULL.",
        "", "## Kiểm tra tham chiếu", "",
        "| Bảng con → bảng cha | Khóa | Không có cha | Thiếu/không xác định khóa con | Trạng thái |",
        "|---|---|---:|---:|---|",
    ])
    for r in relations:
        via = f" qua {r['via']}" if "via" in r else ""
        lines.append(f"| {r['child']} → {r['parent']}{via} | {', '.join(r['key'])} | "
                     f"{r['orphan_rows']} | {r['uncheckable_key_rows']} | {r['status']} |")
    lines.extend([
        "", "Đối soát người học theo học phần và đợt mở. Với bài nộp, suy ra đợt mở từ mã bài đánh giá "
        "chỉ khi mã đó xác định duy nhất một dòng. Dùng kiểm tra tồn tại để mỗi dòng con được đếm một lần.",
        "", "## Quy tắc có phát hiện", "",
        "| Quy tắc | Số dòng hoặc nhóm | Trạng thái |", "|---|---:|---|",
    ])
    checks = [(f"{name}.{c['rule']}", c) for name, s in tables.items() for c in s["checks"]]
    checks.extend((c["rule"], c) for c in cross)
    for rule, c in checks:
        if c["rows"]:
            lines.append(f"| {rule} | {c['rows']} | {c['status']} |")
    totals = ", ".join(f"{status} {sum(c['status'] == status for _, c in checks)}"
                       for status in ("PASS", "FAIL", "REVIEW", "INFO"))
    lines.extend([
        "", f"Kết quả các quy tắc ngoài tham chiếu: {totals}. Danh sách đầy đủ và số 0 nằm trong JSON.",
        "PASS là truy vấn hoàn tất và không ghi nhận vi phạm; FAIL là truy vấn hoàn tất và phát hiện "
        "vi phạm; REVIEW cần diễn giải; INFO ghi nhận bối cảnh.",
        "", "## Diễn giải trước khi làm sạch", "",
        "- Ngày là số ngày tương đối. Đăng ký hoặc tương tác trước ngày bắt đầu, và bài chuyển điểm "
        "có ngày nộp âm, được thống kê riêng. Mốc cuối đợt mở dùng để rà soát thay vì loại dữ liệu.",
        "- Click phải là số nguyên dương trên dòng ghi nhận tương tác. Không đặt trần tùy ý. "
        "Nhóm cùng khóa có số click khác nhau được đếm riêng (đơn vị là nhóm). "
        "Không tự gộp, cộng hoặc bỏ dòng trước khi xác minh mức chi tiết nguồn.",
        "- Dải min/max được ghi cho chỉ số định lượng, không xuất giá trị định danh người học. "
        "Tệp CSV báo cáo có một dòng cho mỗi cột; các chỉ số cấp bảng được lặp lại theo cột.",
        "- Kiểm tra số nguyên theo cú pháp, tránh việc ép kiểu làm tròn. Weight dùng DECIMAL "
        "với tối đa sáu chữ số thập phân. Phân tích dựa trên quy tắc và không bao phủ mọi kiểu ngoại lệ.",
        "- SHA-256 xác định bộ tệp cục bộ và kiểm tra trước/sau, không xác thực nguồn phát hành.",
        "", "## Metadata lần chạy (không dùng để so sánh thống kê)", "",
        *[f"- {key}: {value}" for key, value in runtime.items()],
    ])
    (output / "data_quality_report.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description="Khảo sát chỉ đọc bảy bảng OULAD.")
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--output", type=Path, default=Path("reports/data_profiling"))
    args = parser.parse_args()
    raw, output = args.raw.resolve(), args.output.resolve()
    if output.is_relative_to(raw):
        parser.error("Thư mục báo cáo phải nằm ngoài thư mục dữ liệu nguồn.")
    started = datetime.now(timezone.utc)
    before = snapshot(raw)
    if missing := set(SCHEMA) - before.keys():
        parser.error("Thiếu tệp CSV: " + ", ".join(f"{n}.csv" for n in sorted(missing)))
    cache = Path(".cache").resolve()
    if cache.is_relative_to(raw):
        parser.error("Thư mục bộ nhớ đệm phải nằm ngoài thư mục dữ liệu nguồn.")
    cache.mkdir(exist_ok=True)
    temp = cache / f"oulad-{uuid4().hex}"
    # Default directory permissions inherit the Windows ACL of the local cache.
    temp.mkdir()
    try:
        with duckdb.connect(config={"temp_directory": str(temp), "memory_limit": "768MB",
                                    "threads": 2, "preserve_insertion_order": False}) as db:
            register(db, raw)
            tables = {}
            for name, info in before.items():
                tables[name] = profile_table(db, name, info)
                print(f"{name}: {tables[name]['rows']:,} dòng", flush=True)
            relations, cross = relationship_checks(db), cross_checks(db)
    finally:
        if temp.is_dir() and not any(temp.iterdir()):
            temp.rmdir()
    if snapshot(raw) != before:
        raise SystemExit("CSV thay đổi trong khi chạy. Dừng xuất báo cáo.")
    ended = datetime.now(timezone.utc)
    write_reports(output, tables, relations, cross, {
        "Bắt đầu (UTC)": started.isoformat(), "Kết thúc (UTC)": ended.isoformat(),
        "Thời lượng (giây)": f"{(ended - started).total_seconds():.2f}",
        "Python": platform.python_version(), "DuckDB": duckdb.__version__,
        "Hệ điều hành": platform.platform(),
        "Cấu hình DuckDB": "768 MB giới hạn bộ đệm, 2 luồng, cho phép ghi tạm ra đĩa",
    })


if __name__ == "__main__":
    main()
