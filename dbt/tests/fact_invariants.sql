select 'resource_course_mismatch' as violation where exists (
 select 1 from {{ ref('fact_activity_daily') }} a join {{ ref('dim_resource') }} r using(resource_key) where a.course_key<>r.course_key
)
union all select 'activity_fk' where exists (
 select 1 from {{ ref('fact_activity_daily') }} a
 left join {{ ref('dim_student') }} s using(student_key)
 left join {{ ref('dim_course') }} c using(course_key)
 left join {{ ref('dim_resource') }} r using(resource_key)
 left join {{ ref('dim_relative_day') }} d using(relative_day)
 where s.student_key is null or c.course_key is null or r.resource_key is null or d.relative_day is null
)
union all select 'enrollment_fk' where exists (
 select 1 from {{ ref('fact_enrollment') }} e left join {{ ref('dim_student') }} s using(student_key)
 left join {{ ref('dim_course') }} c using(course_key) where s.student_key is null or c.course_key is null
)
union all select 'invalid_metrics' where exists (
 select 1 from {{ ref('fact_activity_daily') }} where clicks is null or source_row_count is null or eligible_day is null or clicks<=0 or source_row_count<=0
)
union all select 'registration_null_flag' where exists (
 select 1 from {{ ref('fact_enrollment') }} where registration_date_unknown is distinct from (date_registration is null)
)
union all select 'source_eligibility_conflict' where exists (
 select 1 from {{ ref('stg_student_vle') }}
 group by code_module,code_presentation,student_key,id_site,date
 having count(distinct eligible_day)<>1 or count(*) filter(where eligible_day is null)>0
)
