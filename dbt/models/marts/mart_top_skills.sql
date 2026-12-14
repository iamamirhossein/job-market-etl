select
    skill,
    count(distinct job_id) as job_count,
    round(100.0 * count(distinct job_id)
        / (select count(*) from {{ ref('stg_jobs') }}), 1) as pct_of_jobs,
    round(median(salary_mid) filter (where currency = 'USD')) as median_salary_usd,
    count(distinct job_id) filter (
        where currency = 'USD' and salary_mid is not null
    ) as salary_sample_size
from {{ ref('fct_job_skills') }}
group by skill
order by job_count desc, skill
