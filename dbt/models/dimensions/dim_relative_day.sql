{{ config(materialized='table', tags=['gold_dimension']) }}
with observed_days as (
    select date as relative_day from {{ ref('stg_student_vle') }}
    union select date_registration from {{ ref('stg_student_registration') }}
    union select date_unregistration from {{ ref('stg_student_registration') }}
), calendar_days as (
    select cast(d.relative_day as integer) as relative_day
    from (select max(module_presentation_length)::bigint as last_day from {{ ref('stg_courses') }}) c
    cross join lateral range(0, c.last_day+1) d(relative_day)
), days as (
    select relative_day from observed_days where relative_day is not null
    union select relative_day from calendar_days
)
select relative_day,
       floor(relative_day/7.0)::integer as week_index,
       (floor(relative_day/7.0)+1)::integer as week_number
from days
