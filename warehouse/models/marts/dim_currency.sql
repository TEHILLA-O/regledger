{{ config(materialized='table') }}

select distinct
    currency,
    case currency
        when 'JPY' then 0
        when 'BHD' then 3
        else 2
    end as minor_units
from (
    select currency from {{ ref('stg_payments') }}
    union
    select currency from {{ ref('stg_invoices') }}
    union
    select currency from {{ ref('stg_settlements') }}
) as observed
