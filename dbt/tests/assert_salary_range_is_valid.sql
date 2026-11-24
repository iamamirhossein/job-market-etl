select job_id, salary_min, salary_max
from {{ ref('stg_jobs') }}
where salary_min > salary_max
