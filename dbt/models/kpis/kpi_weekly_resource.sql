{{ config(materialized='view', tags=['gold_kpi']) }}
select r.*,c.code_module,c.code_presentation,e.week_number,e.total_clicks,
       100.0*r.resource_clicks/nullif(e.total_clicks,0) as resource_share_pct
from {{ ref('mart_weekly_resource') }} r
join {{ ref('mart_weekly_engagement') }} e using(course_key,week_index)
join {{ ref('dim_course') }} c using(course_key)
