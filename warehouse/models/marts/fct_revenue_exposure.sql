{{ config(materialized='table') }}

select
    exception_id,
    case_key,
    root_cause,
    currency,
    amount_at_risk,
    age_days,
    severity,
    scenario_id
from {{ ref('fct_reconciliation_exceptions') }}
where counts_as_revenue_exposure
  and is_current
  and workflow_status in ('open', 'under_investigation')
