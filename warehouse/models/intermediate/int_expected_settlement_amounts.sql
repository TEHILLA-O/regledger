{{ config(materialized='view') }}

with contractual as (
    select
        settlement_id,
        sum(contractual_amount) as contractual_fee,
        sum(amount) as recorded_fee
    from {{ source('regledger', 'processing_fees') }}
    group by settlement_id
)

select
    settlement.settlement_id,
    settlement.currency,
    settlement.scenario_id,
    settlement.gross_amount,
    settlement.refund_amount,
    settlement.chargeback_amount,
    settlement.adjustment_amount,
    coalesce(contractual.contractual_fee, settlement.fee_amount) as contractual_fee,
    coalesce(contractual.recorded_fee, settlement.fee_amount) as recorded_fee,
    settlement.gross_amount
        - settlement.refund_amount
        - settlement.chargeback_amount
        - settlement.adjustment_amount
        - coalesce(contractual.contractual_fee, settlement.fee_amount) as expected_net,
    settlement.net_amount as actual_net
from {{ ref('stg_settlements') }} as settlement
left join contractual
    on contractual.settlement_id = settlement.settlement_id
