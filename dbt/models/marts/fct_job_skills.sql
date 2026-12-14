with jobs as (
    select
        job_id,
        source,
        category,
        posted_date,
        salary_mid,
        currency,
        lower(concat_ws(' ', title, array_to_string(tags, ' '), description_text))
            as search_text
    from {{ ref('stg_jobs') }}
)

select
    j.job_id,
    j.source,
    j.category,
    j.posted_date,
    j.salary_mid,
    j.currency,
    s.skill,
    s.skill_group
from jobs as j
inner join {{ ref('skills') }} as s
    on regexp_matches(
        j.search_text, '(^|[^a-z0-9])(' || s.pattern || ')($|[^a-z0-9])'
    )
