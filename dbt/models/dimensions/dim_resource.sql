{{ config(materialized='table', tags=['gold_dimension']) }}
select
    {{ stable_json_key(['v.code_module', 'v.code_presentation', 'v.id_site']) }} as resource_key,
    c.course_key, v.id_site, v.activity_type, v.week_from, v.week_to
from {{ ref('stg_vle') }} v
join {{ ref('dim_course') }} c
  on v.code_module=c.code_module and v.code_presentation=c.code_presentation
