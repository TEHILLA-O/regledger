# Reconciliation engine

The engine compares four stages. Match outcome and investigation workflow are different fields. A partially matched invoice can still be `open`.

Confirmed loss is never assigned by the engine. A person writes a revenue-exposure case off, with a reason, and that is the only path to `confirmed_loss`.

## Invoice to payment

Rules run in order:

1. Explicit or manual allocations.
2. A payment whose invoice reference equals the invoice external id, on the same account and currency.
3. A unique amount, account, currency, and date-window pair, and only when each side has exactly one candidate.

A payment cannot be applied beyond its remaining amount. Duplicate captures that share account, currency, amount, date, and invoice reference do not both get allocated. The extra capture is a possible refund liability, not missing revenue, so its amount is not added to revenue exposure.

An invoice inside its due date plus grace, with no payment, is a timing difference. The amount at risk is zero. After grace, the open balance is potential exposure. A cancelled invoice with nothing applied produces no case.

## Payment to settlement

For a settlement:

```text
expected net = gross
             - refunds
             - chargebacks
             - documented adjustments
             - contractual fee
```

The contractual fee is `round(gross × rate, currency scale)` using the active fee contract. If no contract exists, the recorded fee is accepted and is not called excess.

Only two pieces can become revenue exposure:

- the part of the gap that is a fee above the contract
- the remainder, which is an unexplained shortfall

The worked example is stored as scenario `SCN-SHORT`:

```text
captured            10,000.00
contractual fee        200.00
refund                 300.00
expected net         9,500.00
actual net           9,420.00
unexplained             80.00
```

The £200 and £300 are visible in the evidence. They are not exposure. A captured payment with no settlement line is pending while it is inside the account's settlement delay, and potential exposure of the expected net after that. The exposure is the net, so the contractual fee is not counted as money that should have arrived.

A documented chargeback is a legitimate adjustment. It reduces the expected settlement and stays on the review list. It is not added to the exposure total.

## Settlement to bank

Payout reference is trusted. Credits that share a reference are summed, which covers a split payout and a combined payout. If the reference matches and the amounts differ, the exposure is the difference, not the whole payout.

An amount-and-date match is final only when it is unique in both directions. A second statement line with the same account, reference, amount, and value date is treated as a duplicate record and is not matched again.

A missing bank credit, once the timing window has passed, exposes the settlement net. It does not re-expose the gross, and it does not re-expose a shortfall that was already raised against the settlement. In the worked example the bank receives £9,420, so the only revenue exposure is the £80.

## Bank balance

```text
expected close = opening + cleared credits - cleared debits
```

A difference is a statement control break. The evidence says explicitly that the check does not prove a particular payment was received. Balance variances are not added to revenue exposure.

## Priority

```text
score = amount × severity weight × (1 + age_days / 30)
```

Weights are 3, 2, and 1 for high, medium, and low. High starts at 1,000 in currency units, medium at 100. Ranking can use a review item's size even when that item is excluded from the exposure total.

## Reruns

Human workflow (`under_investigation`, `resolved`, `written_off`) is kept when the engine runs again. A written-off case stays a confirmed loss. An open case that the new snapshot no longer produces is resolved with the reason that it was not reproduced, unless a person has already touched it.
