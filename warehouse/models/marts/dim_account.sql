{{ config(materialized='table') }}

select
    id as account_id,
    organisation_id,
    code,
    name,
    account_type,
    currency,
    settles_to_account_id,
    grace_days,
    settlement_delay_days
from {{ source('regledger', 'financial_accounts') }}
