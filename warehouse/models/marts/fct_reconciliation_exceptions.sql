{{ config(materialized='table') }}

select
    id as exception_id,
    case_key,
    stage,
    classification,
    root_cause,
    exposure_family,
    workflow_status,
    currency,
    expected_amount,
    actual_amount,
    difference,
    amount_at_risk,
    counts_as_revenue_exposure,
    counts_as_confirmed_loss,
    severity,
    age_days,
    scenario_id,
    is_current
from {{ source('regledger', 'reconciliation_exceptions') }}
