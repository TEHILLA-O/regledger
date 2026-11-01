# Operations

## Local setup

PostgreSQL 16 is the database. From the repository root, with Docker running:

```powershell
docker compose up -d postgres
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:DATABASE_URL = "postgresql+psycopg://regledger:regledger@localhost:5435/regledger"
$env:PAYMENT_COUNT = "10000"
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m app.seed
.\.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

In another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The API document is http://localhost:8000/docs.

`docker compose up --build` starts Postgres, the API, and the UI together. The first API start migrates and seeds, which takes a few minutes for 10,000 payments.

Copy `.env.example` to `.env` if you want the variables in a file. The checked-in values are for the synthetic demo.

## Demo accounts

| Email | Password | Role |
| --- | --- | --- |
| admin@regledger.demo | DemoAdmin#2026 | Administrator |
| analyst@regledger.demo | DemoAnalyst#2026 | Finance analyst |
| reviewer@regledger.demo | DemoReviewer#2026 | Reviewer |
| auditor@regledger.demo | DemoAuditor#2026 | Auditor |

Change `SECRET_KEY` before any deployment that is not a local demo. Passwords are hashed with PBKDF2-HMAC-SHA256.

## Business date

`DEMO_AS_OF` defaults to 2026-04-15. Reconciliation windows use that date so the seeded timing cases stay timing cases. Set it to the processing date when you load a different book.

## Jobs without Airflow

The interface and these endpoints call the same services:

- `POST /api/v1/jobs/reconciliation`
- `POST /api/v1/jobs/reporting`
- `POST /api/v1/jobs/retention` (administrator)

Repeating a reconciliation with an unchanged snapshot returns the existing run.

## Airflow

```powershell
docker compose --profile orchestration up --build airflow
```

The Airflow image installs dbt. The warehouse project is mounted at `/opt/airflow/dbt` and points at the Compose Postgres service. A fresh container has no metadata database, so a one-off pass migrates it first. When the API is already running on the host, skip the Compose backend and point Airflow at the host:

```powershell
docker compose --profile orchestration run --no-deps --rm -e REGLEDGER_API_URL=http://host.docker.internal:8000 airflow bash -c "airflow db migrate && airflow dags test daily_reconciliation_and_reporting 2026-04-15"
docker compose --profile orchestration run --no-deps --rm airflow bash -c "airflow db migrate && airflow dags test warehouse_transformation 2026-04-15"
```

DAGs live in `airflow/dags`. They sign in and call the API. They do not pass financial rows through XCom. The scheduler is optional: the product works with it stopped.

To exercise the same steps without a scheduler, with the API already running:

```powershell
$env:PYTHONPATH = "airflow/dags"
python -c "from regledger_tasks import daily_pipeline; print(daily_pipeline())"
```

Parsing the DAG files does not require Airflow:

```powershell
python -c "import ast, pathlib; [ast.parse(p.read_text()) for p in pathlib.Path('airflow/dags').glob('*.py')]"
```

## dbt

```powershell
cd warehouse
pip install -r requirements.txt
dbt build --profiles-dir .
```

The profile points at the local demo database. `dbt build` runs the models and the tests, including the £80 shortfall check.

## Tests

```powershell
cd backend
.\.venv\Scripts\python -m pytest
```

Domain and API tests use an in-memory database. They do not need Docker. Do not treat a test as passed unless this command exits zero.

## Logs and failures

Requests get an `x-request-id`. Unhandled errors return `internal_error` and that id. A reconciliation that throws is stored as `failed` and is not shown as succeeded. Ingestion parse failures are a failed batch plus a validation row, not a silent skip.

## Backup and retention

The database is the system of record. Back up PostgreSQL. When retention is enforced, the job deletes expired export files and raw records that no financial row still references, and writes an audit event. Canonical transactions stay.
