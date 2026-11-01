# RegLedger

RegLedger is a financial reconciliation and regulatory-preparation platform. It takes invoices, payments, settlements, and bank statements, turns them into one set of books, and shows which differences are timing, fees, refunds, or money that still needs an explanation.

It is built for a revenue-assurance analyst who has to answer a plain question: the acquirer says the net was 9,420, the contract says it should have been 9,500, and the 200 fee and the 300 refund are not the missing 80.

The shipped database is synthetic. Every screen that shows a figure reads it from the API, which reads it from PostgreSQL or, in the test suite, from the same engine against an isolated database.

## What it is for

- How much should have been collected, captured, settled, and credited.
- Which records match, which are partial, and which are only suggestions.
- Which gap is a contractual fee, a refund, a chargeback, a delay, or an unexplained shortfall.
- Whether a report total can be traced to the rows and the reconciliation run that produced it.

## Architecture

```mermaid
flowchart TD
  files[Source files] --> ingest[Ingestion and quarantine]
  ingest --> raw[PostgreSQL operational tables]
  raw --> engine[Reconciliation and exposure]
  raw --> dbt[dbt staging and marts]
  engine --> api[FastAPI]
  dbt --> api
  api --> ui[React operations UI]
  airflow[Airflow optional] --> api
```

The calculation lives in `backend/app/domain` and does not depend on the web framework. Services persist it. The interface does not invent totals. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/RECONCILIATION_ENGINE.md](docs/RECONCILIATION_ENGINE.md).

## Stack

Python, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL, Pandas, dbt, Airflow, React, TypeScript, Vite, Tailwind, TanStack Query, TanStack Table, Recharts. Docker Compose runs Postgres, the API, and the UI. Airflow is a separate Compose profile because the product has to work when the scheduler is stopped.

## Features

- Invoice, payment, settlement, and bank matching, including splits, combined payouts, partial payments, and duplicates.
- Revenue exposure that does not call a fee or a refund a loss, and does not count the same missing cash twice.
- Upload, mapping, dry-run, quarantine, and idempotent replay.
- A migration workbench with control totals and a rollback that deletes only the rows that migration inserted.
- Internal report templates in CSV, XLSX, and PDF, with stored control totals.
- A warehouse catalogue and dbt marts a BI tool can query. No free-form SQL in the application.
- Trade settlement analytics on a small synthetic book. Not an exchange connection.
- Roles, hashed passwords, and an append-only audit trail.

## Quick start

Docker Desktop has to be running.

Postgres is published on host port 5435 so an existing database on 5432 is left alone. Inside Compose the API still uses `postgres:5432`.

```powershell
docker compose up -d postgres
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:DATABASE_URL = "postgresql+psycopg://regledger:regledger@localhost:5435/regledger"
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m app.seed
.\.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

```powershell
cd frontend
npm install
npm run dev
```

On Linux or macOS the same steps are:

```bash
docker compose up -d postgres
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
export DATABASE_URL=postgresql+psycopg://regledger:regledger@localhost:5435/regledger
.venv/bin/alembic upgrade head
.venv/bin/python -m app.seed
.venv/bin/uvicorn app.main:app --reload --port 8000
# second terminal
cd frontend && npm ci && npm run dev
```

Open http://localhost:5173 and http://localhost:8000/docs. The API lives under `/api/v1`, so the health check is `/api/v1/health`.

Or build the whole stack:

```powershell
docker compose up --build
```

The first seed loads 10,000 payments plus the named scenarios and runs reconciliation. On the Linux test machine it took about 9 seconds.

Demo sign-in, all synthetic:

| Email | Password | Can |
| --- | --- | --- |
| analyst@regledger.demo | DemoAnalyst#2026 | Import, reconcile, investigate, draft reports |
| reviewer@regledger.demo | DemoReviewer#2026 | Decide cases and approve reports |
| auditor@regledger.demo | DemoAuditor#2026 | Read |
| admin@regledger.demo | DemoAdmin#2026 | Everything, including tolerance and users |

A walkthrough is in [docs/DEMO_WALKTHROUGH.md](docs/DEMO_WALKTHROUGH.md). Operations, Airflow, and dbt commands are in [docs/OPERATIONS.md](docs/OPERATIONS.md).

## Sample data

`PAYMENT_COUNT` defaults to 10,000. The generator is deterministic for a given count and seed. Most of the book is a clean chain: invoice, full allocation, 2% fee, settlement net, bank credit. Named scenarios are then added, including partial payments, a not-yet-due invoice, an excess fee, a missing bank credit, split and combined payouts, and the 10,000 / 200 / 300 / 9,420 example.

GBP is the main currency. EUR and USD accounts are included and are not folded into the GBP total. Exchange rates are stored with source, date, and rounding rule for the rare indicative conversion.

Files you can upload:

- `data/samples/payments.csv`
- `data/samples/legacy_payments.csv`

## Tests

```bash
cd backend
.venv/bin/python -m pytest      # Windows: .\.venv\Scripts\python -m pytest
```

The suite covers money rounding, each reconciliation stage, the named scenarios sitting inside the clean population, idempotent ingestion, permissions, migration dry-run, and report control totals. It does not need Postgres. A GitHub Actions workflow also migrates and seeds Postgres.

## Verified run

Checked on 1 November 2026 on Linux with Python 3.12, Node 20 and Postgres 16.6 from the Compose file.

| Check | Result |
| --- | --- |
| `pytest` (backend) | 44 passed in 2.2 s |
| `alembic upgrade head` | applied `0001_initial_schema` |
| `python -m app.seed` | "Seed ready for Harbour Payments Demo", about 9 s |
| `GET /api/v1/health` | ok |
| Login as the analyst, then `/dashboard` and `/revenue-assurance` | both return data |
| `npm run build` (frontend) | ok, with a Vite chunk size warning |
| GitHub Actions | green: tests, Postgres migrate and seed, frontend build, Playwright journey |

Health response:

```json
{"status":"ok","product":"RegLedger","synthetic_data":true,"demo_mode":true,"business_date":"2026-04-15"}
```

From the seeded dashboard (synthetic data): GBP invoice value 3,846,999.19, reconciled 3,846,064.35, match rate 0.9998, unreconciled 1,089.84, potential exposure 1,579.00, 17 open exceptions. EUR and USD are fully matched. The revenue assurance view breaks the GBP gaps down by root cause, for example missing settlement 784.00, missing payment 500.00, missing bank credit 150.00, unexplained shortfall 80.00, underpayment 50.00 and excess fee 15.00.

## Financial assumptions

- Fee rate in the demo contract is 2% of captured gross, half-even to the minor unit, not of the amount after refunds.
- Grace on an invoice is three days. Settlement delay is three days. Bank timing is ten days. Reference matching does not depend on the date window.
- A missing payment before the due date and grace is timing.
- Write-off is the only confirmed loss.
- A statement imbalance does not identify a payment.

## Security

Secrets belong in the environment. The values in `.env.example` are for the local demo. Audit records cannot be updated or deleted in PostgreSQL. The explorer cannot run arbitrary SQL.

## Configuration

Settings are read from the environment. `.env.example` lists them:

| Variable | Purpose | Example |
| --- | --- | --- |
| `DATABASE_URL` | Postgres connection | `postgresql+psycopg://regledger:regledger@localhost:5435/regledger` |
| `SECRET_KEY` | Signs access tokens. Change it outside the demo | `dev-only-not-for-production` |
| `DEMO_MODE`, `DEMO_AS_OF` | Fixes the business date for the demo | `true`, `2026-04-15` |
| `REPORTING_TIMEZONE` | Reporting day boundary | `Europe/London` |
| `ACCESS_TOKEN_MINUTES` | Token lifetime | `720` |
| `CORS_ORIGINS` | Allowed UI origins | `http://localhost:5173` |
| `SEED_ON_STARTUP`, `PAYMENT_COUNT` | Seed when the API starts, and how many payments | `true`, `10000` |
| `VITE_API_URL` | API address used by the browser bundle | `http://localhost:8000` |

## Project structure

```text
backend/     FastAPI app, domain logic in app/domain, Alembic migrations, tests
frontend/    React, TypeScript and Vite operations UI, Playwright journey
warehouse/   dbt project with staging and marts
airflow/     optional scheduler image and DAGs
data/        sample upload files, export and upload folders
docs/        architecture, engine, data dictionary, lineage, operations
scripts/     dev.ps1 helper for Windows
```

## Known limitations

- Retention is a stored policy. Nothing is purged automatically.
- Airflow is optional and is not required for a reconciliation.
- The interface displays money with the browser's currency formatter. The figures themselves are computed in Decimal on the server and in the exports.
- This is not a certified regulatory submission, a core banking system, or a trading venue.
- The Makefile and `scripts/dev.ps1` assume Windows. Linux commands are given above.
- The dashboard GBP potential exposure (1,579.00) and the revenue assurance potential exposure total (1,639.00) differ on the seeded data. They may use different bases; this was not investigated.
- The frontend bundle triggers Vite's chunk size warning.
- Performance with real volumes has not been measured yet.

## Status

A working portfolio project on synthetic data. Tests, migrations, seed and the analyst journey run in CI. It has not been used with real financial data or by real users.

## Further reading

- [docs/DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md)
- [docs/DATA_LINEAGE.md](docs/DATA_LINEAGE.md)
- [docs/REPORTING_ASSUMPTIONS.md](docs/REPORTING_ASSUMPTIONS.md)
- [docs/PROGRESS.md](docs/PROGRESS.md)

## Licence

MIT. See [LICENSE](LICENSE).

More of my work: https://cv.omnitest.dev/
