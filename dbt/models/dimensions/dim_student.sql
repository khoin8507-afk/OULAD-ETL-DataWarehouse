{{ config(materialized='table', tags=['gold_dimension']) }}
select distinct student_key, '{{ var('gold_hmac_key_version') }}'::varchar as key_version
from {{ ref('stg_student_registration') }}
