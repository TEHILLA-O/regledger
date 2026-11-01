# Data lineage

```text
source file
  -> raw_records.source_payload          original cells
  -> canonical table                     typed amount, currency, dates, batch_id, raw_record_id
  -> reconciliation_matches.evidence     the bridge the engine used
  -> reconciliation_exceptions           classification, amount at risk, case key
  -> reporting_runs.control_totals       the numbers written into the export
  -> dbt marts                           the same operational rows, shaped for a BI tool
```

A report stores the reconciliation run ids and ingestion batch ids it could see at generation time. The CSV detail rows are summed again and compared with the control total before the run is marked succeeded. If that cross-foot fails, the run is `failed_validation` and cannot be approved.

## dbt

dbt models live in `warehouse/models` and read the operational tables as sources. They do not create those tables. Alembic does.

| Model | Grain | What it adds |
| --- | --- | --- |
| stg_invoices, stg_payments, stg_settlements, stg_bank_transactions | one source row | stable column names |
| int_payment_allocations | payment | allocated and unallocated amount |
| int_expected_settlement_amounts | settlement | expected net from gross, deductions, and the stored contractual fee |
| int_bank_cash_movements | account, currency, day | cleared credits and debits |
| fct_payments, fct_settlements, fct_reconciliation_exceptions | as named | facts |
| fct_revenue_exposure | exception | only current open revenue exposure |
| fct_trade_settlements | trade | instrument, counterparty, settlement status |
| dim_account, dim_currency, dim_date | dimension | |
| mart_reconciliation_summary | currency | captured volume |
| mart_revenue_assurance | currency, root cause | exposure |
| mart_regulatory_reporting | currency | settlement bridge totals |

`fct_revenue_exposure` filters on `counts_as_revenue_exposure`, so a fee-only or timing row cannot appear there by accident. The contractual fee in the intermediate model is the amount already stored on `processing_fees`, which the generator and the engine both produced with half-even rounding. The mart does not round the fee a second time.

The test `assert_shortfall_gap` fails if scenario `SCN-SHORT` is not an 80 currency-unit gap.

Power BI, or any other SQL client, can read the `mart_*` and `fct_*` relations in the public schema. The application explorer previews the same names and refuses arbitrary SQL.

## What a number is not allowed to do

- A dashboard percentage without a printed numerator and denominator.
- A cross-currency total without a stored rate.
- A balance variance described as a missing payment.
- An export total that cannot be recomputed from the exported rows.
