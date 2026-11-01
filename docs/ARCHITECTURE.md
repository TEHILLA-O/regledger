# Architecture

RegLedger is a modular monolith. One FastAPI process owns ingestion, reconciliation, investigations, and reporting. PostgreSQL is the system of record. dbt builds read-only analytical models on top of that database. Airflow, when it is running, calls the same HTTP jobs a person can start from the interface.

```text
files and legacy extracts
        |
        v
FastAPI ingestion ----> raw_records, rejected_records
        |
        v
canonical financial tables
        |
        +--> reconciliation engine --> matches, cases, audit
        |
        +--> dbt staging, intermediate, marts
        |
        v
dashboard, investigations, exports
```

## Why a monolith

The hard problem is a single consistent snapshot: the invoice, the payment, the fee, and the bank line have to be read together. Splitting that across services would add failure modes without making the arithmetic clearer. Airflow is an optional scheduler around the same services, not a second implementation.

## Layers

- `backend/app/domain` calculates. It uses `Decimal` and does not import FastAPI or SQLAlchemy. Tests exercise it directly.
- `backend/app/services` load and store those results. A reconciliation run is marked succeeded only after the rows are written.
- `backend/app/api` checks the role and calls a service.
- `backend/app/synthetic` builds a deterministic book, including named breaks such as the £80 unexplained settlement gap.
- `warehouse` reads the operational tables. It does not ingest files and it does not own the schema migration.
- `frontend` renders the API. It does not calculate exposure.

## Money

Amounts are `NUMERIC(20, 4)` in PostgreSQL and `Decimal` in Python. Currency scale is applied with an explicit rounding rule, default half-even. Totals are never added across currencies. An indicative conversion is returned only when an exchange rate, its source, its date, and its rounding rule are stored.

## Time

Event timestamps are timezone-aware UTC. Business dates (`transaction_date`, `value_date`, `due_date`) are kept as dates because that is what the source file actually said. The demonstration uses a fixed business date of 15 April 2026 so settlement windows stay meaningful. Production would pass the processing date into the same policy object.

## Identity and reruns

Financial rows are unique on account plus external id. Loading a file whose bytes were already imported returns the original batch. Reconciliation hashes the input snapshot and the policy. The same hash returns the existing successful run unless the caller forces a new one. Cases are unique on organisation plus case key, so a rerun updates the open case instead of inserting a twin. Engine allocations are replaced; explicit and manual allocations are not.

## Access

Roles are administrator, finance analyst, reviewer, and read-only auditor. Import confirmation, rule changes, reconciliation, case decisions, report approval, and user administration are separate permissions. Audit rows and exception status history are append-only in PostgreSQL.

## What is deliberately absent

There is no message bus, no microservice split, and no machine-learning matcher. Ambiguous candidates are not auto-finalised. The product does not claim a regulator has certified an export.
