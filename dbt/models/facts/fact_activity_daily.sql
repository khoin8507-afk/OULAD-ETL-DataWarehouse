{{ config(materialized='table', tags=['gold_fact']) }}
-- Preserve physical multiplicity. Eligibility is retained as metadata, never a filter.
with activity as (
    select code_module, code_presentation, student_key, id_site, date as relative_day,
           sum(sum_click)::bigint as clicks,
           count(*)::bigint as source_row_count,
           bool_and(eligible_day) as eligible_day
    from {{ ref('stg_student_vle') }}
    group by code_module, code_presentation, student_key, id_site, date
)
select a.student_key, c.course_key, r.resource_key, a.relative_day,
       a.clicks, a.source_row_count, a.eligible_day
from activity a
join {{ ref('dim_student') }} s on a.student_key=s.student_key
join {{ ref('dim_course') }} c
  on a.code_module=c.code_module and a.code_presentation=c.code_presentation
join {{ ref('dim_resource') }} r on r.course_key=c.course_key and r.id_site=a.id_site
join {{ ref('dim_relative_day') }} d on a.relative_day=d.relative_day
