select
    j.job_id,
    j.source,
    j.category,
    j.posted_date,
    j.salary_mid,
    j.currency,
    unnest(j.tags) as skill
from {{ ref('stg_jobs') }} as j
where j.tag_count > 0
