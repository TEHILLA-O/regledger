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

- `python -m pytest` in `backend`: 42 passed (13.61s on the last run).
- `alembic upgrade head` on PostgreSQL 16.6, host port 5435.
- Seed of 10,000 payments plus scenarios, then reconciliation. The stored run reports 30,063 matches and 17 cases, and took 128,161 ms.
- `dbt build`: 18 models and 23 tests, PASS=41, including `assert_shortfall_gap`.
- Frontend `npm run build` completed before the later header and report-error edits.
- Browser walkthrough on 1 November 2026 against the seeded database: sign-in, overview totals, the £80 shortfall with fee and refund evidence, an investigation note and status change, reconciliation evidence for the £50 statement gap, ingestion dry-run (1 accepted, 2 quarantined), migration dry-run (target 0), warehouse preview of `fct_revenue_exposure`, report generation with control total GBP 1,579.00 and a CSV download, analyst approval refused, trades, audit, and settings. A 390px-wide viewport still shows the overview cards.
- `daily_pipeline()` against the running API returned the existing reconciliation run and a succeeded report. The Airflow scheduler container was not started.

## Known limits

- Retention is recorded and not purged.
- Playwright has not been run.
- Confirmed loss stays zero until a person writes a revenue case off. The £80 case was moved to under investigation during the walkthrough and was not written off.
- The host database port is 5435 because 5432 and 5433 were already taken on this machine.
