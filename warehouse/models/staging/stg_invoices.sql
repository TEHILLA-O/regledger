{{ config(materialized='view') }}

select
    id as invoice_id,
    organisation_id,
    account_id,
    external_id,
    currency,
    amount,
    issue_date,
    due_date,
    status,
    scenario_id,
    batch_id,
    raw_record_id
from {{ source('regledger', 'invoices') }}
