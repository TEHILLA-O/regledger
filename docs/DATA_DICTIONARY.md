# Data dictionary

Amounts are `NUMERIC(20, 4)`. Rates are `NUMERIC(18, 8)`. Primary keys are UUID strings. External ids are unique per financial account so a replay cannot insert a second transaction.

## Identity and access

| Table | Purpose |
| --- | --- |
| organisations | Tenant. Holds the reporting timezone and base currency. |
| roles | administrator, finance_analyst, reviewer, auditor. |
| users | Email, display name, password hash. No password is copied to the audit log. |
| user_roles | Many roles per user. |

## Ingestion

| Table | Purpose |
| --- | --- |
| data_sources | A named feed and its canonical type. |
| mapping_profiles | Source column to canonical field, with a version. |
| ingestion_batches | File hash, counts, dry-run flag, and status. |
| source_files | Where the bytes were stored. |
| raw_records | Immutable source payload, one per file row. |
| rejected_records | Rows that failed validation, with reasons. |
| validation_results | Batch-level checks. |

## Financial

| Table | Purpose |
| --- | --- |
| financial_accounts | Merchant or bank account, currency, grace days, settlement delay, and the bank account a merchant settles to. |
| fee_contracts | Percentage rate, currency, and effective dates. |
| invoices / invoice_lines | Amount due, dates, status, scenario id. |
| payments | Captured amount, business date, UTC timestamp, invoice reference. |
| payment_allocations | Amount of a payment applied to an invoice. Source is explicit, manual, or engine. Unique per pair. |
| settlements / settlement_lines | Gross, fee, refund, chargeback, adjustment, net, payout reference. |
| processing_fees | Recorded fee and the contractual amount. `is_excess` marks a fee above contract. |
| refunds / chargebacks | Documented deductions. They reduce expected settlement. |
| bank_transactions | Direction plus absolute amount. Cleared or pending. |
| bank_balance_snapshots | Opening and closing balance for a statement date and sequence. |
| exchange_rates | Rate, source, date, rounding rule. |
| accounting_adjustments | A dated adjustment that does not overwrite a source row. |

`migration_run_id` on a payment records which migration inserted it. Rollback deletes only those ids.

## Reconciliation and audit

| Table | Purpose |
| --- | --- |
| reconciliation_rules | The named hierarchy. Windows and tolerance live in settings and are read by the engine. |
| reconciliation_runs | Status, snapshot hash, counts, duration. Succeeded only after persistence. |
| reconciliation_matches | Outcome, rule, confidence, amounts, evidence, explanation. |
| reconciliation_match_members | The invoices, payments, settlements, or bank lines in a match. |
| reconciliation_exceptions | One current case per case key. Classification is separate from workflow status. |
| exception_evidence | Engine evidence snapshots. |
| exception_comments | Investigation notes. |
| exception_status_history | Append-only status changes. |
| audit_events | Append-only actor, action, entity, and a safe change summary. |
| app_settings | Tolerance, reporting preferences, retention policy. |

`counts_as_revenue_exposure` is true only for open potential shortfalls and excess deductions. `counts_as_confirmed_loss` is set by write-off.

## Reporting and trades

| Table | Purpose |
| --- | --- |
| reporting_runs | Template version, period, cutoff, batch ids, reconciliation run ids, control totals, validation, approval. |
| migration_runs | Mapping, readiness, control totals, rejected preview, and the ids that rollback may remove. |
| instruments / counterparties | Small trade dimensions. |
| trade_records / trade_settlements | Synthetic trades and their settlement status. |

## Scenario id

Generated breaks carry a `scenario_id` such as `SCN-SHORT`. It is there so a test and an analyst can find the known case. It is not a financial key.
