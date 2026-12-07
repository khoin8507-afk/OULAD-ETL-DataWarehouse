select 'stg_courses' as model where (select count(*) from {{ ref('stg_courses') }}) <> (select count(*) from {{ source('silver', 'courses') }})
union all
select 'stg_student_registration' as model where (select count(*) from {{ ref('stg_student_registration') }}) <> (select count(*) from {{ source('silver', 'studentRegistration') }})
union all
select 'stg_student_vle' as model where (select count(*) from {{ ref('stg_student_vle') }}) <> (select count(*) from {{ source('silver', 'studentVle') }})
union all
select 'stg_vle' as model where (select count(*) from {{ ref('stg_vle') }}) <> (select count(*) from {{ source('silver', 'vle') }})
