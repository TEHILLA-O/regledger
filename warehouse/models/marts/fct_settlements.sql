{{ config(materialized='table') }}

select
    settlement_id,
    currency,
    scenario_id,
    gross_amount,
    contractual_fee,
    recorded_fee,
    refund_amount,
    chargeback_amount,
    expected_net,
    actual_net,
    expected_net - actual_net as commercial_gap
from {{ ref('int_expected_settlement_amounts') }}
