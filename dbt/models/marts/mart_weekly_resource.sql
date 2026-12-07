{{ config(materialized='table', tags=['gold_mart']) }}
with types as (
    select distinct course_key,activity_type from {{ ref('dim_resource') }}
), activity as (
    select a.course_key,(a.relative_day//7)::integer as week_index,r.activity_type,
           sum(a.clicks)::bigint as resource_clicks
    from {{ ref('fact_activity_daily') }} a
    join {{ ref('dim_course') }} c using(course_key)
    join {{ ref('dim_resource') }} r on a.resource_key=r.resource_key and a.course_key=r.course_key
    where a.eligible_day and a.clicks>0 and a.relative_day between 0 and c.module_presentation_length
    group by a.course_key,week_index,r.activity_type
)
select w.course_key,w.week_index,t.activity_type,coalesce(a.resource_clicks,0)::bigint as resource_clicks
from {{ ref('mart_weekly_engagement') }} w join types t using(course_key)
left join activity a using(course_key,week_index,activity_type)
