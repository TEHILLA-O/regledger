{{ config(materialized='table') }}

select
    currency,
    count(*) as settlement_count,
    sum(gross_amount) as gross_amount,
    sum(contractual_fee) as contractual_fee,
    sum(refund_amount) as refund_amount,
    sum(chargeback_amount) as chargeback_amount,
    sum(expected_net) as expected_net,
    sum(actual_net) as actual_net,
    sum(commercial_gap) as commercial_gap
from {{ ref('fct_settlements') }}
group by currency
