select 'enrollment_rows' as violation where
 (select count(*) from {{ ref('fact_enrollment') }})<>(select count(*) from {{ ref('stg_student_registration') }})
union all select 'activity_source_rows' where
 (select sum(source_row_count) from {{ ref('fact_activity_daily') }})<>(select count(*) from {{ ref('stg_student_vle') }})
union all select 'click_total' where
 (select sum(clicks) from {{ ref('fact_activity_daily') }})<>(select sum(sum_click) from {{ ref('stg_student_vle') }})
union all select 'activity_groups' where
 (select count(*) from {{ ref('fact_activity_daily') }})<>(select count(*) from (
 select 1 from {{ ref('stg_student_vle') }} group by code_module,code_presentation,student_key,id_site,date
 ))
union all select 'registration_nulls' where
 (select count(*) from {{ ref('fact_enrollment') }} where date_registration is null)<>
 (select count(*) from {{ ref('stg_student_registration') }} where date_registration is null)
union all select 'negative_activity_rows' where
 (select coalesce(sum(source_row_count),0) from {{ ref('fact_activity_daily') }} where relative_day<0)<>
 (select count(*) from {{ ref('stg_student_vle') }} where date<0)
