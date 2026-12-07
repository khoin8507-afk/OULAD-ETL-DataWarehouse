{{ config(tags=['gold_kpi']) }}
select 'base_missing_or_changed' as violation from (
 select m.*,c.code_module,c.code_presentation from {{ ref('mart_weekly_engagement') }} m join {{ ref('dim_course') }} c using(course_key)
 except all select course_key,week_index,week_number,week_start_day,week_end_day,eligible_students,total_clicks,active_students,active_student_days,code_module,code_presentation from {{ ref('kpi_weekly_engagement') }})
union all
select 'base_extra_or_changed' from (
 select course_key,week_index,week_number,week_start_day,week_end_day,eligible_students,total_clicks,active_students,active_student_days,code_module,code_presentation from {{ ref('kpi_weekly_engagement') }}
 except all select m.*,c.code_module,c.code_presentation from {{ ref('mart_weekly_engagement') }} m join {{ ref('dim_course') }} c using(course_key))
union all
select 'resource_missing_or_changed' from (
 select r.*,c.code_module,c.code_presentation,e.week_number,e.total_clicks from {{ ref('mart_weekly_resource') }} r join {{ ref('mart_weekly_engagement') }} e using(course_key,week_index) join {{ ref('dim_course') }} c using(course_key)
 except all select course_key,week_index,activity_type,resource_clicks,code_module,code_presentation,week_number,total_clicks from {{ ref('kpi_weekly_resource') }})
union all
select 'resource_extra_or_changed' from (
 select course_key,week_index,activity_type,resource_clicks,code_module,code_presentation,week_number,total_clicks from {{ ref('kpi_weekly_resource') }}
 except all select r.*,c.code_module,c.code_presentation,e.week_number,e.total_clicks from {{ ref('mart_weekly_resource') }} r join {{ ref('mart_weekly_engagement') }} e using(course_key,week_index) join {{ ref('dim_course') }} c using(course_key))
union all
select 'ratio_or_inactive_formula' from {{ ref('kpi_weekly_engagement') }}
where (eligible_students>0 and abs(active_rate*eligible_students-100.0*active_students)>1e-9*eligible_students)
 or (active_students>0 and (abs(avg_clicks_per_active*active_students-total_clicks)>1e-9*active_students or abs(avg_active_days*active_students-active_student_days)>1e-9*active_students))
union all
select 'resource_share_formula' from {{ ref('kpi_weekly_resource') }} where total_clicks>0 and abs(resource_share_pct*total_clicks-100.0*resource_clicks)>1e-9*total_clicks
