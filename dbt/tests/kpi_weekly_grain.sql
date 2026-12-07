{{ config(tags=['gold_kpi']) }}
select 'engagement_grain' as violation from {{ ref('kpi_weekly_engagement') }} group by course_key,week_index having count(*)<>1
union all
select 'resource_grain' from {{ ref('kpi_weekly_resource') }} group by course_key,week_index,activity_type having count(*)<>1
