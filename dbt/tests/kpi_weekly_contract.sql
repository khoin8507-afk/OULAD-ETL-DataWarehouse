{{ config(tags=['gold_kpi']) }}
with totals as (
 select course_key,week_index,sum(resource_clicks) as clicks,sum(resource_share_pct) as share,
 count(resource_share_pct) as shares from {{ ref('kpi_weekly_resource') }} group by course_key,week_index
)
select 'engagement_range_or_null' as violation from {{ ref('kpi_weekly_engagement') }}
where active_students>eligible_students or inactive_students<0 or inactive_students<>eligible_students-active_students
 or (eligible_students=0 and active_rate is not null) or (eligible_students>0 and (active_rate is null or not isfinite(active_rate) or active_rate<0 or active_rate>100))
 or (active_students=0 and (avg_clicks_per_active is not null or avg_active_days is not null))
 or (active_students>0 and (avg_clicks_per_active is null or not isfinite(avg_clicks_per_active) or avg_clicks_per_active<0 or avg_active_days is null or not isfinite(avg_active_days) or avg_active_days<1 or avg_active_days>week_end_day-week_start_day+1))
union all
select 'resource_range_or_null' from {{ ref('kpi_weekly_resource') }}
where (total_clicks=0 and resource_share_pct is not null) or (total_clicks>0 and (resource_share_pct is null or not isfinite(resource_share_pct) or resource_share_pct<0 or resource_share_pct>100))
union all
select 'resource_sum' from {{ ref('kpi_weekly_engagement') }} e left join totals t using(course_key,week_index)
where coalesce(t.clicks,0)<>e.total_clicks or (e.total_clicks>0 and (t.share is null or abs(t.share-100)>1e-9)) or (e.total_clicks=0 and coalesce(t.shares,0)<>0)
