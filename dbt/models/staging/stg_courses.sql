-- Pass-through staging: retain all rows, types, NULLs and physical multiplicity.
select
    "code_module",
    "code_presentation",
    "module_presentation_length",
    "source_row_number",
    "source_sha256"
from {{ source('silver', 'courses') }}
