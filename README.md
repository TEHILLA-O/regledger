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

Open http://localhost:5173 and http://localhost:8000/docs.

Or build the whole stack:

```powershell
docker compose up --build
```

The first seed loads 10,000 payments plus the named scenarios and runs reconciliation. That is the slow step.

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

```powershell
cd backend
.\.venv\Scripts\python -m pytest
```

The suite covers money rounding, each reconciliation stage, the named scenarios sitting inside the clean population, idempotent ingestion, permissions, migration dry-run, and report control totals. It does not need Postgres. A GitHub Actions workflow also migrates and seeds Postgres.

## Financial assumptions

- Fee rate in the demo contract is 2% of captured gross, half-even to the minor unit, not of the amount after refunds.
- Grace on an invoice is three days. Settlement delay is three days. Bank timing is ten days. Reference matching does not depend on the date window.
- A missing payment before the due date and grace is timing.
- Write-off is the only confirmed loss.
- A statement imbalance does not identify a payment.

## Security

Secrets belong in the environment. The values in `.env.example` are for the local demo. Audit records cannot be updated or deleted in PostgreSQL. The explorer cannot run arbitrary SQL.

## Known limitations

- Retention is a stored policy. Nothing is purged automatically.
- Airflow is optional and is not required for a reconciliation.
- The interface displays money with the browser's currency formatter. The figures themselves are computed in Decimal on the server and in the exports.
- This is not a certified regulatory submission, a core banking system, or a trading venue.

## Further reading

- [docs/DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md)
- [docs/DATA_LINEAGE.md](docs/DATA_LINEAGE.md)
- [docs/REPORTING_ASSUMPTIONS.md](docs/REPORTING_ASSUMPTIONS.md)
