-- Pass-through staging: retain all rows, types, NULLs and physical multiplicity.
select
    "id_site",
    "code_module",
    "code_presentation",
    "activity_type",
    "week_from",
    "week_to",
    "source_row_number",
    "source_sha256",
    "planned_window_unknown",
    "planned_window_incomplete"
from {{ source('silver', 'vle') }}
