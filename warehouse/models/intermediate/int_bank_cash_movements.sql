{{ config(materialized='view') }}

select
    account_id,
    currency,
    value_date,
    sum(case when direction = 'credit' and posting_status = 'cleared' then amount else 0 end) as cleared_credits,
    sum(case when direction = 'debit' and posting_status = 'cleared' then amount else 0 end) as cleared_debits
from {{ ref('stg_bank_transactions') }}
group by account_id, currency, value_date
