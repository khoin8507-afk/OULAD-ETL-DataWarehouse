{{ config(materialized='table', tags=['gold_mart']) }}
with weeks as (
    select c.course_key, w.week_index::integer as week_index,
           (w.week_index+1)::integer as week_number,
           (7*w.week_index)::integer as week_start_day,
           least(7*w.week_index+6,c.module_presentation_length)::integer as week_end_day
    from {{ ref('dim_course') }} c
    cross join lateral range(0,c.module_presentation_length//7+1) w(week_index)
), population as (
    select w.course_key,w.week_index,count(distinct e.student_key)::bigint as eligible_students
    from weeks w left join {{ ref('fact_enrollment') }} e
      on e.course_key=w.course_key and e.date_registration is not null
     and greatest(e.date_registration,w.week_start_day)<=least(coalesce(e.date_unregistration-1,w.week_end_day),w.week_end_day)
    group by w.course_key,w.week_index
), activity as (
    select a.course_key,(a.relative_day//7)::integer as week_index,
           sum(a.clicks)::bigint as total_clicks,
           count(distinct a.student_key)::bigint as active_students,
           count(distinct (a.student_key,a.relative_day))::bigint as active_student_days
    from {{ ref('fact_activity_daily') }} a join {{ ref('dim_course') }} c using(course_key)
    where a.eligible_day and a.clicks>0 and a.relative_day between 0 and c.module_presentation_length
    group by a.course_key,week_index
)
select w.*,p.eligible_students,coalesce(a.total_clicks,0)::bigint as total_clicks,
       coalesce(a.active_students,0)::bigint as active_students,
       coalesce(a.active_student_days,0)::bigint as active_student_days
from weeks w join population p using(course_key,week_index)
left join activity a using(course_key,week_index)
