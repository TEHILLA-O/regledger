{{ config(materialized='table') }}

select
    payment_id,
    organisation_id,
    account_id,
    external_id,
    currency,
    amount,
    transaction_date,
    status,
    scenario_id
from {{ ref('stg_payments') }}
