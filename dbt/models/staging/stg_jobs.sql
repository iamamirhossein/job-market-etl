select
    job_id,
    source,
    source_job_id,
    source_url,
    title,
    company,
    coalesce(location, 'Unknown') as location,
    coalesce(category, 'Unknown') as category,
    salary_min,
    salary_max,
    currency,
    case
        when salary_min is not null and salary_max is not null
            then (salary_min + salary_max) / 2
        else coalesce(salary_min, salary_max)
    end as salary_mid,
    tags,
    description_text,
    len(tags) as tag_count,
    posted_at,
    cast(posted_at as date) as posted_date,
    first_seen_at,
    last_seen_at
from {{ source('raw', 'jobs') }}
