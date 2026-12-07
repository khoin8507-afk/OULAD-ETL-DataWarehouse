{{ config(materialized='view', tags=['gold_kpi']) }}
select m.*,c.code_module,c.code_presentation,
       100.0*m.active_students/nullif(m.eligible_students,0) as active_rate,
       1.0*m.total_clicks/nullif(m.active_students,0) as avg_clicks_per_active,
       1.0*m.active_student_days/nullif(m.active_students,0) as avg_active_days,
       m.eligible_students-m.active_students as inactive_students
from {{ ref('mart_weekly_engagement') }} m
join {{ ref('dim_course') }} c using(course_key)
