-- Pass-through staging: retain all rows, types, NULLs and physical multiplicity.
select
    "code_module",
    "code_presentation",
    "student_key",
    "id_site",
    "date",
    "sum_click",
    "source_row_number",
    "source_sha256",
    "week_index",
    "pre_course_activity",
    "post_course_activity",
    "registration_date_unknown",
    "activity_scope",
    "eligible_day"
from {{ source('silver', 'studentVle') }}
