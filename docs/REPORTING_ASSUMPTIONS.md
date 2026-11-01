# Reporting assumptions

Exports are internal templates for regulatory preparation. Nothing in this repository is a certified return, and the PDF says so on the page.

## Templates

| Type | What it contains |
| --- | --- |
| transaction_volume, payment_activity | Payments in the period. The control total is captured amount by currency. |
| settlement_reconciliation | Settlement components and net. Control total is net by currency, with gross alongside. |
| outstanding_balances | Invoices still issued or partially paid. |
| financial_exceptions, revenue_assurance | Current cases. The control total is open revenue exposure, not every case amount. |
| trade_settlement_exposure | Trades in the period. The control total is notional of failed and delayed trades only. |
| uk_payment_services_activity | Payment count, captured value, refund value, and chargeback value by currency. The control total is captured value. The columns follow the public categories in UK payment-statistics publications. The export says it is a preparation template, not a Bank of England or Payment Systems Regulator return. |

Each run stores:

- report type and template version
- period start and end
- generation time as the data cutoff
- source batch ids present on payments
- reconciliation run ids that had succeeded
- control totals
- validation results
- the user and time of approval, once a reviewer approves

## Validation

The period must end on or after it starts. The amount column in the export is summed again, in Decimal, and compared with the stored control total. Currency totals are separate. A run that fails validation stays unapprovable.

## Currency and time

Figures are not combined across GBP, EUR, and USD. The demonstration clock is 15 April 2026, matching `DEMO_AS_OF`, so a report for January to April covers the seeded book. The reporting timezone on the organisation is Europe/London and is a label for readers. Stored timestamps are UTC.

## Fee and settlement bridge

The report does not re-decide which differences are leakage. It prints the case classification the engine and the investigators already stored. A refund or a contractual fee reduces a settlement and is not, by itself, a loss line.

## Rounding

Currency amounts use half-even rounding to the minor unit unless a setting changes the rule. The warehouse reuses the contractual fee already stored at that precision.

## Retention

The retention setting records how long raw records and exports are kept. An administrator, or the daily pipeline, runs the job. It deletes expired export files and unreferenced raw records. It does not delete canonical financial rows. If enforcement is off, the job records that it skipped and deletes nothing.
