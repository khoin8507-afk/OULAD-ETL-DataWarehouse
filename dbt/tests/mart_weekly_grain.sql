{{ config(tags=['gold_mart']) }}
select 'engagement_grain' as violation from {{ ref('mart_weekly_engagement') }}
group by course_key,week_index having count(*)<>1
union all
select 'resource_grain' from {{ ref('mart_weekly_resource') }}
group by course_key,week_index,activity_type having count(*)<>1
