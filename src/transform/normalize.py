"""Explicit Silver schema and approved flags. No imputation or deduplication."""
from scripts.profile_oulad import SCHEMA


TYPES = {
    'id_assessment': 'BIGINT', 'id_student': 'BIGINT', 'id_site': 'BIGINT',
    'date': 'INTEGER', 'date_submitted': 'INTEGER', 'date_registration': 'INTEGER',
    'date_unregistration': 'INTEGER', 'module_presentation_length': 'INTEGER',
    'num_of_prev_attempts': 'INTEGER', 'studied_credits': 'INTEGER',
    'sum_click': 'BIGINT', 'week_from': 'INTEGER', 'week_to': 'INTEGER',
    'weight': 'DECIMAL(9,4)', 'score': 'DECIMAL(5,2)', 'is_banked': 'BOOLEAN',
    'disability': 'BOOLEAN',
}
NULLABLE = {
    'assessments': {'date'}, 'courses': set(), 'studentAssessment': {'score'},
    'studentInfo': {'imd_band'}, 'studentRegistration': {'date_registration', 'date_unregistration'},
    'studentVle': set(), 'vle': {'week_from', 'week_to'},
}


def cast_expression(column):
    if column == 'disability':
        return "(disability = 'Y')"
    if column == 'is_banked':
        return '(CAST(is_banked AS BIGINT) = 1)'
    return f'CAST("{column}" AS {TYPES.get(column, "VARCHAR")})'


def typed_views(db):
    for name, (columns, _) in SCHEMA.items():
        projection = ','.join(f'{cast_expression(c)} AS "{c}"' for c in columns.split())
        db.execute(f'CREATE OR REPLACE TEMP VIEW t_{name} AS SELECT {projection},'
                   f'source_row_number,source_sha256 FROM b_{name}')


def silver_view(db, name):
    columns = SCHEMA[name][0].split()
    projection = [f'm.student_key' if c == 'id_student' else f't."{c}"' for c in columns]
    projection += ['t.source_row_number', 't.source_sha256']
    joins = ''
    if 'id_student' in columns:
        joins += ' JOIN student_identity m USING(id_student)'
    if name == 'studentInfo':
        projection += ["CASE WHEN t.imd_band='10-20' THEN '10-20%' ELSE t.imd_band END AS imd_band_normalized"]
    if name == 'assessments':
        projection += ['t.date IS NULL AS deadline_unknown']
    if name == 'vle':
        projection += ['(t.week_from IS NULL AND t.week_to IS NULL) AS planned_window_unknown',
                       '((t.week_from IS NULL) <> (t.week_to IS NULL)) AS planned_window_incomplete']
    if name == 'studentRegistration':
        joins += ' JOIN t_courses c USING(code_module,code_presentation) JOIN t_studentInfo i USING(code_module,code_presentation,id_student)'
        projection += ['t.date_registration IS NULL AS registration_date_unknown',
                       'coalesce(t.date_unregistration<t.date_registration,false) AS registration_window_reversed',
                       'coalesce(t.date_registration<0,false) AS registration_before_course',
                       'coalesce(t.date_unregistration>c.module_presentation_length,false) AS unregistration_after_course',
                       "((i.final_result='Withdrawn' AND t.date_unregistration IS NULL) OR (i.final_result<>'Withdrawn' AND t.date_unregistration IS NOT NULL)) AS outcome_registration_inconsistent"]
    if name == 'studentAssessment':
        joins += ' JOIN t_assessments a USING(id_assessment) JOIN t_courses c ON a.code_module=c.code_module AND a.code_presentation=c.code_presentation'
        projection += ['t.date_submitted<0 AS submission_before_course',
                       't.date_submitted>c.module_presentation_length AS submission_after_course',
                       't.score IS NULL AS score_unknown']
    if name == 'studentVle':
        joins += ' JOIN t_courses c USING(code_module,code_presentation) JOIN t_studentRegistration r USING(code_module,code_presentation,id_student)'
        reason = """CASE WHEN t.date<0 THEN 'pre_course'
            WHEN t.date>c.module_presentation_length THEN 'post_course'
            WHEN r.date_registration IS NULL THEN 'registration_unknown'
            WHEN t.date<r.date_registration THEN 'before_registration'
            WHEN r.date_unregistration IS NOT NULL AND t.date>=r.date_unregistration THEN 'from_unregistration'
            WHEN t.sum_click<=0 THEN 'invalid_click' ELSE 'eligible' END"""
        projection += ['floor(t.date/7.0)::INTEGER AS week_index', 't.date<0 AS pre_course_activity',
                       't.date>c.module_presentation_length AS post_course_activity',
                       'r.date_registration IS NULL AS registration_date_unknown',
                       f'{reason} AS activity_scope', f"({reason})='eligible' AS eligible_day"]
    sql = f'SELECT {",".join(projection)} FROM t_{name} t{joins}'
    db.execute(f'CREATE OR REPLACE TEMP VIEW expected_{name} AS {sql}')


def make_identity(db, secret):
    from src.transform.pseudonymize import student_key
    names = [n for n, (columns, _) in SCHEMA.items() if 'id_student' in columns.split()]
    db.execute('CREATE TEMP TABLE student_ids AS '+ ' UNION '.join(
        f'SELECT id_student FROM t_{n}' for n in names))
    db.create_function('hmac_student', lambda value: student_key(secret, value), ['BIGINT'], 'VARCHAR')
    db.execute('CREATE TEMP TABLE student_identity AS SELECT id_student,hmac_student(id_student) AS student_key FROM student_ids')
