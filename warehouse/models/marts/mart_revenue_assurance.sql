{{ config(materialized='table') }}

select
    currency,
    root_cause,
    count(*) as case_count,
    sum(amount_at_risk) as amount_at_risk
from {{ ref('fct_revenue_exposure') }}
group by currency, root_cause
