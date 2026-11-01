{{ config(materialized='view') }}

select
    payment.payment_id,
    payment.currency,
    payment.amount as captured_amount,
    coalesce(sum(allocation.amount), 0) as allocated_amount,
    payment.amount - coalesce(sum(allocation.amount), 0) as unallocated_amount
from {{ ref('stg_payments') }} as payment
left join {{ source('regledger', 'payment_allocations') }} as allocation
    on allocation.payment_id = payment.payment_id
where payment.status = 'captured'
group by payment.payment_id, payment.currency, payment.amount
