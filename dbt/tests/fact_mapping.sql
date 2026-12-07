with resource_map as (
 select code_module,code_presentation,id_site,
        sha256(cast(json_array(code_module,code_presentation) as varchar)) as course_key,
        sha256(cast(json_array(code_module,code_presentation,id_site) as varchar)) as resource_key
 from {{ ref('stg_vle') }}
), expected_enrollment as (
 select student_key,sha256(cast(json_array(code_module,code_presentation) as varchar)) as course_key,
        date_registration,date_unregistration,registration_date_unknown
 from {{ ref('stg_student_registration') }}
), source_activity as (
 select code_module,code_presentation,student_key,id_site,date as relative_day,
        sum(sum_click)::bigint as clicks,count(*)::bigint as source_row_count,min(eligible_day) as eligible_day
 from {{ ref('stg_student_vle') }} group by code_module,code_presentation,student_key,id_site,date
), expected_activity as (
 select a.student_key,r.course_key,r.resource_key,a.relative_day,a.clicks,a.source_row_count,a.eligible_day
 from source_activity a join resource_map r using(code_module,code_presentation,id_site)
), enrollment_difference as (
 (select * from expected_enrollment except all select * from {{ ref('fact_enrollment') }})
 union all (select * from {{ ref('fact_enrollment') }} except all select * from expected_enrollment)
), activity_difference as (
 (select * from expected_activity except all select * from {{ ref('fact_activity_daily') }})
 union all (select * from {{ ref('fact_activity_daily') }} except all select * from expected_activity)
)
select 'enrollment_mapping' as violation where exists(select 1 from enrollment_difference)
union all select 'activity_mapping' where exists(select 1 from activity_difference)
