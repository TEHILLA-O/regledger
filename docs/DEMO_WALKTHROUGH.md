# Demo walkthrough

The book is synthetic. The business date is 15 April 2026. Sign in as the finance analyst.

## 1. Overview

The GBP cards are payment volume, reconciled value, unreconciled value, match rate, potential exposure, and confirmed loss. Confirmed loss is zero until a write-off. The match rate shows its numerator and denominator. The weekly bars are captured GBP volume from the database.

## 2. The £80

Open Revenue assurance and find `unexplained_shortfall` for scenario `SCN-SHORT`.

The evidence is the bridge: captured 10,000, contractual fee 200, refund 300, expected net 9,500, actual net 9,420, unexplained 80. The fee and the refund are in the evidence and are not the amount at risk. The bank credit for that payout is 9,420, so there is no second exposure for the same cash.

## 3. A timing case

Filter exceptions for scenario `SCN-NOT-DUE`. The invoice is not due yet. Writing it off as a confirmed loss is rejected.

## 4. An investigation

Open the partial payment (`SCN-PARTIAL`, 50 still due). Add a note. A reviewer can write it off. The classification becomes confirmed loss, it leaves the potential-exposure total, and a later reconciliation does not reopen it or create a second case.

## 5. Ingestion

In Ingestion, choose Payments and the canonical mapping. Upload `data/samples/payments.csv` as a dry run. One row is accepted, two are rejected (a bad amount and an unknown account). Confirm a corrected file, then upload the same bytes again and confirm the batch id does not change and the payment count does not grow.

## 6. Migration

Open Migration and run the built-in legacy sample as a dry run. The readiness report shows the in-file duplicate, the invalid currency, the bad date, and the missing amount. Target row count stays zero. A later execution, once the file is clean, inserts only new keys and rollback removes only those ids.

## 7. Warehouse

The explorer lists operational tables and dbt models. Built tables preview a few rows. Models that have not been built say so. There is no SQL editor.

## 8. Reporting

Generate Revenue assurance for 1 January 2026 to 30 April 2026. The control total is the open exposure by currency. Download CSV, XLSX, or PDF. The PDF states that it is an internal template. A reviewer can approve a run that passed validation.

## 9. Trades and audit

Trade analytics shows completion, failed settlements, delays, and notional by asset class. It does not claim an exchange connection. The audit trail shows the reconciliation, the comment, the write-off, and the report.

## Named scenarios

| Id | What you should see |
| --- | --- |
| SCN-SHORT | £80 potential exposure. Fee and refund are not exposure. |
| SCN-EXCESS-FEE | £15 excess over the 2% contract. |
| SCN-PARTIAL | £50 still due on a past-due invoice. |
| SCN-MISSING | £500 invoice with no payment, after grace. |
| SCN-NOT-DUE | Timing. Amount at risk zero. |
| SCN-UNSETTLED | Missing settlement for the net after the contractual fee (£784 on £800). |
| SCN-DELAY | Still inside the settlement window. |
| SCN-MISSING-BANK | Bank exposure equals the settlement net, not the gross. |
| SCN-CHARGEBACK | Review item. Not in the exposure total. |
| SCN-DUP-PAY | Duplicate capture. Not revenue leakage. |
| SCN-BAL-GAP | Statement close is £50 under the cleared movement. Not tied to a payment. |
