{{ config(materialized='view') }}

select
    id as bank_transaction_id,
    organisation_id,
    account_id,
    external_id,
    currency,
    direction,
    amount,
    case when direction = 'credit' then amount else -amount end as signed_amount,
    value_date,
    reference,
    posting_status,
    scenario_id
from {{ source('regledger', 'bank_transactions') }}
