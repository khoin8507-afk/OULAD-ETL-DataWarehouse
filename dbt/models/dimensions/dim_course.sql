{{ config(materialized='table', tags=['gold_dimension']) }}
select
    {{ stable_json_key(['code_module', 'code_presentation']) }} as course_key,
    code_module, code_presentation, module_presentation_length
from {{ ref('stg_courses') }}
