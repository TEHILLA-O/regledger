{{ config(materialized='table') }}

select
    currency,
    count(*) as payment_count,
    sum(amount) as captured_amount
from {{ ref('fct_payments') }}
where status = 'captured'
group by currency
