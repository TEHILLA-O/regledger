{{ config(materialized='view') }}

select
    id as payment_id,
    organisation_id,
    account_id,
    external_id,
    currency,
    amount,
    transaction_date,
    invoice_reference,
    status,
    scenario_id,
    batch_id
from {{ source('regledger', 'payments') }}
where status <> 'failed'
