from pydantic import BaseModel


class SkillStat(BaseModel):
    skill: str
    job_count: int
    pct_of_jobs: float
    median_salary_usd: float | None
    salary_sample_size: int


class CategorySalary(BaseModel):
    category: str
    jobs_with_salary: int
    min_salary_usd: float
    median_salary_usd: float
    max_salary_usd: float
