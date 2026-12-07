select 'registration_student' as violation where exists (
 select student_key from {{ ref('stg_student_registration') }} except select student_key from {{ ref('dim_student') }}
)
union all select 'activity_student' where exists (
 select student_key from {{ ref('stg_student_vle') }} except select student_key from {{ ref('dim_student') }}
)
union all select 'activity_resource_course' where exists (
 select 1 from {{ ref('stg_student_vle') }} a
 left join {{ ref('dim_course') }} c on a.code_module=c.code_module and a.code_presentation=c.code_presentation
 left join {{ ref('dim_resource') }} r on r.course_key=c.course_key and r.id_site=a.id_site
 where c.course_key is null or r.resource_key is null
)
union all select 'student_key_format' where exists (
 select 1 from {{ ref('dim_student') }} where not regexp_full_match(student_key,'[0-9a-f]{64}')
)
union all select 'course_grain' where exists (
 select 1 from {{ ref('dim_course') }} group by code_module,code_presentation having count(*)<>1
)
union all select 'resource_grain' where exists (
 select 1 from {{ ref('dim_resource') }} group by course_key,id_site having count(*)<>1
)
