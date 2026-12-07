{{ config(materialized='table', tags=['gold_fact']) }}
select r.student_key, c.course_key,
       r.date_registration, r.date_unregistration, r.registration_date_unknown
from {{ ref('stg_student_registration') }} r
join {{ ref('dim_student') }} s on r.student_key=s.student_key
join {{ ref('dim_course') }} c
  on r.code_module=c.code_module and r.code_presentation=c.code_presentation
