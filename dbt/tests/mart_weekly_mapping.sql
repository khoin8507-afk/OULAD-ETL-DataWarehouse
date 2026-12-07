{{ config(tags=['gold_mart']) }}
-- Independent denominator via registered DAYS; numerator recomputes time eligibility.
with days as (
 select c.course_key,d.relative_day::integer as relative_day,(d.relative_day//7)::integer as week_index
 from {{ ref('dim_course') }} c cross join lateral range(0,c.module_presentation_length+1) d(relative_day)
), population as materialized (
 select d.course_key,d.week_index,count(distinct e.student_key)::bigint as eligible_students
 from days d left join {{ ref('fact_enrollment') }} e on d.course_key=e.course_key
 and e.date_registration is not null and e.date_registration<=d.relative_day
 and (e.date_unregistration is null or d.relative_day<e.date_unregistration)
 group by d.course_key,d.week_index
), valid_activity as materialized (
 select a.*,(a.relative_day//7)::integer as week_index
 from {{ ref('fact_activity_daily') }} a
 join {{ ref('fact_enrollment') }} e using(student_key,course_key)
 join {{ ref('dim_course') }} c using(course_key)
 where a.clicks>0 and a.relative_day between 0 and c.module_presentation_length
 and e.date_registration is not null and e.date_registration<=a.relative_day
 and (e.date_unregistration is null or a.relative_day<e.date_unregistration)
), activity as materialized (
 select course_key,week_index,sum(clicks)::hugeint as total_clicks,
 count(distinct student_key)::bigint as active_students,count(distinct (student_key,relative_day))::bigint as active_student_days
 from valid_activity group by course_key,week_index
), expected_engagement as materialized (
 select p.course_key,p.week_index,p.eligible_students,coalesce(a.total_clicks,0) as total_clicks,
 coalesce(a.active_students,0) as active_students,coalesce(a.active_student_days,0) as active_student_days
 from population p left join activity a using(course_key,week_index)
), resource_activity as materialized (
 select a.course_key,a.week_index,r.activity_type,sum(a.clicks)::hugeint as resource_clicks
 from valid_activity a join {{ ref('dim_resource') }} r on a.resource_key=r.resource_key and a.course_key=r.course_key
 group by a.course_key,a.week_index,r.activity_type
), expected_resource as materialized (
 select p.course_key,p.week_index,r.activity_type,coalesce(a.resource_clicks,0) as resource_clicks
 from population p join (select distinct course_key,activity_type from {{ ref('dim_resource') }}) r using(course_key)
 left join resource_activity a using(course_key,week_index,activity_type)
)
select 'engagement_missing_or_different' as violation from (
 select * from expected_engagement except all select course_key,week_index,eligible_students,total_clicks,active_students,active_student_days from {{ ref('mart_weekly_engagement') }})
union all
select 'engagement_extra_or_different' from (
 select course_key,week_index,eligible_students,total_clicks,active_students,active_student_days from {{ ref('mart_weekly_engagement') }} except all select * from expected_engagement)
union all
select 'resource_missing_or_different' from (select * from expected_resource except all select * from {{ ref('mart_weekly_resource') }})
union all
select 'resource_extra_or_different' from (select * from {{ ref('mart_weekly_resource') }} except all select * from expected_resource)
