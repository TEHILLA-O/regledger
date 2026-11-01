-- The worked example must remain an £80 gap after contractual fees and the refund.
select settlement_id
from {{ ref('fct_settlements') }}
where scenario_id = 'SCN-SHORT'
  and commercial_gap <> 80
