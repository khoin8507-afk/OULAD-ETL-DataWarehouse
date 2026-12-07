select 'enrollment_pk' as violation where exists (
 select 1 from {{ ref('fact_enrollment') }} group by student_key,course_key having count(*)<>1
)
union all select 'activity_pk' where exists (
 select 1 from {{ ref('fact_activity_daily') }} group by student_key,course_key,resource_key,relative_day having count(*)<>1
)
