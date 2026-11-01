{{ config(materialized='view') }}

select
    id as settlement_id,
    organisation_id,
    account_id,
    external_id,
    currency,
    gross_amount,
    fee_amount,
    refund_amount,
    chargeback_amount,
    adjustment_amount,
    net_amount,
    settlement_date,
    payout_reference,
    status,
    scenario_id
from {{ source('regledger', 'settlements') }}
