-- Independent source projections: no source joins that could multiply enrollment/student rows.
with expected_student as (
 select distinct student_key, '{{ var('gold_hmac_key_version') }}'::varchar as key_version from {{ ref('stg_student_registration') }}
), expected_course as (
 select sha256(cast(json_array(code_module,code_presentation) as varchar)) as course_key,
        code_module,code_presentation,module_presentation_length from {{ ref('stg_courses') }}
), expected_resource as (
 select sha256(cast(json_array(code_module,code_presentation,id_site) as varchar)) as resource_key,
        sha256(cast(json_array(code_module,code_presentation) as varchar)) as course_key,
        id_site,activity_type,week_from,week_to from {{ ref('stg_vle') }}
), student_difference as (
 (select * from expected_student except all select * from {{ ref('dim_student') }})
 union all (select * from {{ ref('dim_student') }} except all select * from expected_student)
), course_difference as (
 (select * from expected_course except all select * from {{ ref('dim_course') }})
 union all (select * from {{ ref('dim_course') }} except all select * from expected_course)
), resource_difference as (
 (select * from expected_resource except all select * from {{ ref('dim_resource') }})
 union all (select * from {{ ref('dim_resource') }} except all select * from expected_resource)
)
select 'dim_student' as model where exists(select 1 from student_difference)
union all select 'dim_course' where exists(select 1 from course_difference)
union all select 'dim_resource' where exists(select 1 from resource_difference)
