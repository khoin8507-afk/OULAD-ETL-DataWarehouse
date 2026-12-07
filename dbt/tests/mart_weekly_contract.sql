{{ config(tags=['gold_mart']) }}
with expected_weeks as (
 select c.course_key,w.week_index::integer as week_index
 from {{ ref('dim_course') }} c cross join lateral range(0,c.module_presentation_length//7+1) w(week_index)
), expected_types as (
 select w.course_key,w.week_index,r.activity_type from expected_weeks w
 join (select distinct course_key,activity_type from {{ ref('dim_resource') }}) r using(course_key)
), resource_totals as (
 select course_key,week_index,sum(resource_clicks) as clicks from {{ ref('mart_weekly_resource') }} group by course_key,week_index
)
select 'engagement_domain' as violation from {{ ref('mart_weekly_engagement') }} m join {{ ref('dim_course') }} c using(course_key)
where m.week_index<0 or m.week_number is null or m.week_number<>m.week_index+1
 or m.week_start_day is null or m.week_start_day<>7*m.week_index
 or m.week_end_day is null or m.week_end_day<>least(7*m.week_index+6,c.module_presentation_length)
 or m.eligible_students<0 or m.total_clicks<0 or m.active_students<0 or m.active_student_days<0
 or m.active_students>m.eligible_students or m.active_student_days<m.active_students
 or m.active_student_days>(m.week_end_day-m.week_start_day+1)*m.active_students
 or (m.active_students=0 and (m.total_clicks<>0 or m.active_student_days<>0))
union all
select 'resource_negative' from {{ ref('mart_weekly_resource') }} where resource_clicks<0
union all
select 'resource_total' from {{ ref('mart_weekly_engagement') }} e left join resource_totals r using(course_key,week_index)
where coalesce(r.clicks,0)<>e.total_clicks
union all
select 'missing_week' from (select * from expected_weeks except all select course_key,week_index from {{ ref('mart_weekly_engagement') }})
union all
select 'extra_week' from (select course_key,week_index from {{ ref('mart_weekly_engagement') }} except all select * from expected_weeks)
union all
select 'missing_type_week' from (select * from expected_types except all select course_key,week_index,activity_type from {{ ref('mart_weekly_resource') }})
union all
select 'extra_type_week' from (select course_key,week_index,activity_type from {{ ref('mart_weekly_resource') }} except all select * from expected_types)
