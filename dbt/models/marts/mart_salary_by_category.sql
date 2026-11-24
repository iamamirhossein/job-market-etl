select
    category,
    count(*) as jobs_with_salary,
    round(min(salary_min)) as min_salary_usd,
    round(median(salary_mid)) as median_salary_usd,
    round(max(salary_max)) as max_salary_usd
from {{ ref('stg_jobs') }}
where currency = 'USD' and salary_mid is not null
group by category
order by median_salary_usd desc
