with source_days as (
 select date as relative_day from {{ ref('stg_student_vle') }}
 union select date_registration from {{ ref('stg_student_registration') }}
 union select date_unregistration from {{ ref('stg_student_registration') }}
), calendar as (
 select cast(d.relative_day as integer) as relative_day
 from (select max(module_presentation_length)::bigint as last_day from {{ ref('stg_courses') }}) c
 cross join lateral range(0,c.last_day+1) d(relative_day)
), expected as (
 select relative_day from source_days where relative_day is not null
 union select relative_day from calendar
), missing as (select relative_day from expected except select relative_day from {{ ref('dim_relative_day') }}),
extra as (select relative_day from {{ ref('dim_relative_day') }} except select relative_day from expected)
select 'missing_day' as violation where exists(select 1 from missing)
union all select 'extra_day' where exists(select 1 from extra)
union all select 'week_formula' where exists(
 select 1 from {{ ref('dim_relative_day') }} where week_index<>floor(relative_day/7.0)::integer or week_number<>week_index+1
)
union all select 'course_end_missing' where exists (
 select module_presentation_length from {{ ref('stg_courses') }} except select relative_day from {{ ref('dim_relative_day') }}
)
