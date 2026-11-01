# Progress

## Current phase

The first working version is in place and has been exercised against PostgreSQL, dbt, the API, and the interface.

## Implemented

- Exact decimal money, currency scale, and half-even rounding.
- Invoice, settlement, bank, and balance reconciliation, with double-allocation prevention.
- Exposure classes that keep fees, refunds, timing, duplicates, and balance breaks out of the revenue total.
- Idempotent ingestion, quarantine, and file replay.
- Migration dry-run, control totals, and rollback of only the inserted ids.
- Reporting runs with control totals, CSV, XLSX, and PDF.
- Synthetic book of 10,000 payments plus named scenarios, seeded into PostgreSQL and reconciled.
- Role-based API, append-only audit triggers, and a React operations UI bound to those endpoints.
- dbt staging views, intermediate views, and marts. The explorer lists views as well as tables.
- Airflow DAG files. The daily task function calls the same API the interface uses.

## Tests and checks that ran

- `python -m pytest` in `backend`: 44 passed (19.93s), including the retention job and an inactive rule.
- `alembic upgrade head` on PostgreSQL 16.6, host port 5435.
- Seed of 10,000 payments plus scenarios, then reconciliation. The stored run reports 30,063 matches and 17 cases. The first persist took 128,161 ms. After bulk inserts and account-indexed candidate lookup, a forced rerun took 45,427 ms and stored the captured payment amount on every settlement payment member.
- `dbt build`: 18 models and 23 tests, PASS=41, including `assert_shortfall_gap`.
- Frontend `npm run build` completed before the later header and report-error edits.
- Browser walkthrough on 1 November 2026 against the seeded database: sign-in, overview totals, the £80 shortfall with fee and refund evidence, an investigation note and status change, reconciliation evidence for the £50 statement gap, ingestion dry-run (1 accepted, 2 quarantined), migration dry-run (target 0), warehouse preview of `fct_revenue_exposure`, report generation with control total GBP 1,579.00 and a CSV download, analyst approval refused, trades, audit, and settings. A 390px-wide viewport still shows the overview cards.
- Playwright journey on 1 November 2026: analyst upload dry-run (1 accepted, 2 rejected), reconciliation, the £80 case, a note, and the revenue report total 1,579.00. 1 passed.
- The seeded retention setting is enforced. An administrator run removed 0 raw records and 0 files, and the book stayed at 10,027 payments. An analyst receives 403.
- `uk_payment_services_activity` succeeded. Captured-value control totals were EUR 202,028.56, GBP 3,846,304.19, and USD 182,610.15.
- Airflow image with dbt installed. `daily_reconciliation_and_reporting` for 2026-04-15 succeeded against the host API: 5 sources, an existing reconciliation run, a succeeded revenue report, and retention enforced with 0 deletions. `warehouse_transformation` ran `dbt build` inside the container: PASS=41, WARN=0, ERROR=0. The scheduler was not left running.

## Known limits

- Retention deletes expired export files and unreferenced raw records when enforcement is on. Canonical financial rows are kept. The demo windows are 2,555 days for raw records and 365 days for exports, so this book is inside the window.
- Confirmed loss stays zero until a person writes a revenue case off. The £80 case was moved to under investigation during the walkthrough and was not written off.
- The host database port is 5435 because 5432 and 5433 were already taken on this machine.
