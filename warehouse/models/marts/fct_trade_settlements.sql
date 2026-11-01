{{ config(materialized='table') }}

select
    trade.external_id as trade_reference,
    instrument.asset_class,
    instrument.code as instrument_code,
    counterparty.name as counterparty_name,
    trade.trade_date,
    trade.settlement_date,
    trade.currency,
    trade.quantity,
    trade.price,
    trade.notional,
    trade.fees,
    trade.status as trade_status,
    settlement.status as settlement_status,
    settlement.fail_reason
from {{ source('regledger', 'trade_records') }} as trade
join {{ source('regledger', 'instruments') }} as instrument
    on instrument.id = trade.instrument_id
join {{ source('regledger', 'counterparties') }} as counterparty
    on counterparty.id = trade.counterparty_id
left join {{ source('regledger', 'trade_settlements') }} as settlement
    on settlement.trade_id = trade.id
