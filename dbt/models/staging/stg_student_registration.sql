-- Pass-through staging: retain all rows, types, NULLs and physical multiplicity.
select
    "code_module",
    "code_presentation",
    "student_key",
    "date_registration",
    "date_unregistration",
    "source_row_number",
    "source_sha256",
    "registration_date_unknown",
    "registration_window_reversed",
    "registration_before_course",
    "unregistration_after_course",
    "outcome_registration_inconsistent"
from {{ source('silver', 'studentRegistration') }}
