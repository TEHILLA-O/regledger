"""Read-only warehouse catalogue.

Table previews are limited to names in this catalogue. The endpoint does not
accept SQL from the caller.
"""

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

CATALOG = [
    {"name": "invoices", "layer": "operational", "description": "Issued invoices, including source provenance and currency."},
    {"name": "payments", "layer": "operational", "description": "Captured and other payment records from source systems."},
    {"name": "settlements", "layer": "operational", "description": "Acquirer or processor settlement headers."},
    {"name": "bank_transactions", "layer": "operational", "description": "Statement lines, signed by direction rather than by a negative amount."},
    {"name": "bank_balance_snapshots", "layer": "operational", "description": "Opening and closing balances by statement date."},
    {"name": "reconciliation_exceptions", "layer": "operational", "description": "Current and historical discrepancy cases."},
    {"name": "stg_invoices", "layer": "staging", "description": "dbt: invoices with standardised status and date fields."},
    {"name": "stg_payments", "layer": "staging", "description": "dbt: payments restricted to the columns used downstream."},
    {"name": "stg_settlements", "layer": "staging", "description": "dbt: settlement components in a stable column order."},
    {"name": "stg_bank_transactions", "layer": "staging", "description": "dbt: cleared and pending bank movements."},
    {"name": "int_expected_settlement_amounts", "layer": "intermediate", "description": "dbt: contractual fee and expected net per settlement."},
    {"name": "int_bank_cash_movements", "layer": "intermediate", "description": "dbt: signed cleared cash movement by account and day."},
    {"name": "fct_payments", "layer": "mart", "description": "Payment fact for analytical tools."},
    {"name": "fct_settlements", "layer": "mart", "description": "Settlement fact with expected and actual net."},
    {"name": "fct_reconciliation_exceptions", "layer": "mart", "description": "Exception fact. Revenue exposure is a flag, not every row."},
    {"name": "fct_revenue_exposure", "layer": "mart", "description": "Only cases that count as revenue exposure."},
    {"name": "fct_trade_settlements", "layer": "mart", "description": "Trade and settlement status for the analytics module."},
    {"name": "dim_account", "layer": "mart", "description": "Merchant and bank accounts."},
    {"name": "dim_currency", "layer": "mart", "description": "Currencies observed in the books, with minor-unit scale."},
    {"name": "mart_reconciliation_summary", "layer": "mart", "description": "Currency-level reconciliation totals for dashboards and Power BI."},
    {"name": "mart_revenue_assurance", "layer": "mart", "description": "Exposure by root cause and currency."},
    {"name": "mart_regulatory_reporting", "layer": "mart", "description": "Period measures used by internal reporting templates."},
]


def _relations(session: Session) -> set[str]:
    inspector = inspect(session.get_bind())
    # Staging models are views. Marts are tables. Both are queryable.
    return set(inspector.get_table_names()) | set(inspector.get_view_names())


def catalogue(session: Session) -> list[dict]:
    existing = _relations(session)
    rows = []
    for item in CATALOG:
        count = None
        if item["name"] in existing:
            count = session.execute(text(f'SELECT COUNT(*) FROM "{item["name"]}"')).scalar_one()
        rows.append({**item, "exists": item["name"] in existing, "row_count": count, "quality": "not_built" if item["name"] not in existing else "available"})
    return rows


def preview(session: Session, table_name: str, limit: int, offset: int) -> dict:
    allowed = {item["name"] for item in CATALOG}
    if table_name not in allowed:
        raise ValueError("That dataset is not available in the warehouse explorer")
    existing = _relations(session)
    if table_name not in existing:
        return {"table": table_name, "columns": [], "rows": [], "total": 0}
    total = session.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar_one()
    result = session.execute(text(f'SELECT * FROM "{table_name}" LIMIT :limit OFFSET :offset'), {"limit": limit, "offset": offset})
    columns = list(result.keys())
    rows = []
    for record in result:
        rows.append({column: _cell(value) for column, value in zip(columns, record)})
    return {"table": table_name, "columns": columns, "rows": rows, "total": total}


def _cell(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)
