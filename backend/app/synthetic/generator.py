"""Deterministic synthetic books.

Amounts come from a fixed formula and from named scenarios. Nothing in here is
sampled from a clock or from an unseeded random generator, so a reconciliation
run on the same payment_count produces the same pennies.

The clean population is internally balanced. Named scenarios then introduce
the specific breaks the product is meant to explain.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from app.domain.money import money, percent_fee

NAMESPACE = uuid.UUID("6f9c0b5e-1c3a-4f2e-9a11-0b5e1c3a4f2e")
AS_OF = date(2026, 4, 15)
FEE_RATE = Decimal("0.02")
PERIOD_START = date(2026, 1, 1)


def stable_id(name: str) -> str:
    return str(uuid.uuid5(NAMESPACE, name))


def _ts(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 12, 0, tzinfo=timezone.utc)


@dataclass
class Dataset:
    as_of: date
    payment_count: int
    accounts: list[dict] = field(default_factory=list)
    fee_contracts: list[dict] = field(default_factory=list)
    invoices: list[dict] = field(default_factory=list)
    invoice_lines: list[dict] = field(default_factory=list)
    payments: list[dict] = field(default_factory=list)
    allocations: list[dict] = field(default_factory=list)
    settlements: list[dict] = field(default_factory=list)
    settlement_lines: list[dict] = field(default_factory=list)
    fees: list[dict] = field(default_factory=list)
    refunds: list[dict] = field(default_factory=list)
    chargebacks: list[dict] = field(default_factory=list)
    bank_transactions: list[dict] = field(default_factory=list)
    balances: list[dict] = field(default_factory=list)
    exchange_rates: list[dict] = field(default_factory=list)
    instruments: list[dict] = field(default_factory=list)
    counterparties: list[dict] = field(default_factory=list)
    trades: list[dict] = field(default_factory=list)
    trade_settlements: list[dict] = field(default_factory=list)
    expectations: list[dict] = field(default_factory=list)

    def tables(self) -> dict[str, list[dict]]:
        return {
            "financial_accounts": self.accounts,
            "fee_contracts": self.fee_contracts,
            "invoices": self.invoices,
            "invoice_lines": self.invoice_lines,
            "payments": self.payments,
            "payment_allocations": self.allocations,
            "settlements": self.settlements,
            "settlement_lines": self.settlement_lines,
            "processing_fees": self.fees,
            "refunds": self.refunds,
            "chargebacks": self.chargebacks,
            "bank_transactions": self.bank_transactions,
            "bank_balance_snapshots": self.balances,
            "exchange_rates": self.exchange_rates,
            "instruments": self.instruments,
            "counterparties": self.counterparties,
            "trade_records": self.trades,
            "trade_settlements": self.trade_settlements,
        }


def build_dataset(
    organisation_id: str,
    payment_count: int = 10000,
    as_of: date = AS_OF,
    seed: int = 42,
) -> Dataset:
    if payment_count < 1:
        raise ValueError("payment_count must be positive")
    data = Dataset(as_of=as_of, payment_count=payment_count)
    merchants, banks = _accounts(data, organisation_id)
    _clean_population(data, organisation_id, merchants, payment_count, seed)
    _scenarios(data, organisation_id, merchants["gbp-harbour"], banks["bank-gbp"])
    _balances(data, banks)
    _fx_and_trades(data, organisation_id)
    return data


def integrity_errors(dataset: Dataset) -> list[str]:
    """Known breaks are listed. Everything else has to balance."""
    errors: list[str] = []
    allowed_header_gaps = {"SCN-SHORT": Decimal("80.00")}
    for row in dataset.settlements:
        currency = row["currency"]
        components = money(
            row["gross_amount"] - row["fee_amount"] - row["refund_amount"] - row["chargeback_amount"] - row["adjustment_amount"],
            currency,
        )
        gap = money(components - row["net_amount"], currency)
        allowed = allowed_header_gaps.get(row["scenario_id"] or "", Decimal("0.00"))
        if gap != allowed:
            errors.append(f"{row['external_id']} header gap {gap} != {allowed}")

    nets: dict[str, Decimal] = {}
    for row in dataset.settlements:
        if row["status"] != "settled":
            continue
        nets.setdefault(row["payout_reference"], Decimal("0"))
        nets[row["payout_reference"]] += row["net_amount"]
    credits: dict[str, Decimal] = {}
    seen: set[tuple] = set()
    for row in dataset.bank_transactions:
        if row["direction"] != "credit":
            continue
        identity = (row["account_id"], row["reference"], str(row["amount"]), row["value_date"].isoformat())
        if identity in seen:
            continue
        seen.add(identity)
        if row["reference"] in {"UNKNOWN-CREDIT"}:
            continue
        credits.setdefault(row["reference"], Decimal("0"))
        credits[row["reference"]] += row["amount"]
    for reference, net in nets.items():
        if reference == "SCN-NOBANK":
            if reference in credits:
                errors.append("missing-bank scenario unexpectedly has a credit")
            continue
        currency = next(row["currency"] for row in dataset.settlements if row["payout_reference"] == reference)
        arrived = money(credits.get(reference, Decimal("0")), currency)
        if arrived != money(net, currency):
            errors.append(f"{reference} bank {arrived} != settlement net {net}")
    return errors


def _accounts(data: Dataset, organisation_id: str):
    merchants = {
        "gbp-harbour": ("Harbour Goods", "GBP", "bank-gbp"),
        "gbp-moor": ("Moor & Co", "GBP", "bank-gbp"),
        "gbp-wick": ("Wick Studio", "GBP", "bank-gbp"),
        "gbp-quay": ("Quay Market", "GBP", "bank-gbp"),
        "eur-lyon": ("Lyon Atelier", "EUR", "bank-eur"),
        "usd-cedar": ("Cedar Supply", "USD", "bank-usd"),
    }
    banks = {
        "bank-gbp": ("Harbour Operating GBP", "GBP"),
        "bank-eur": ("Lyon Operating EUR", "EUR"),
        "bank-usd": ("Cedar Operating USD", "USD"),
    }
    bank_ids = {code: stable_id(f"account:{code}") for code in banks}
    for code, (name, currency) in banks.items():
        data.accounts.append(
            {
                "id": bank_ids[code],
                "organisation_id": organisation_id,
                "code": code,
                "name": name,
                "account_type": "bank",
                "currency": currency,
                "external_ref": code.upper(),
                "settles_to_account_id": None,
                "grace_days": 0,
                "settlement_delay_days": 1,
                "created_at": _ts(date(2025, 12, 1)),
            }
        )
    merchant_ids = {}
    for code, (name, currency, bank_code) in merchants.items():
        account_id = stable_id(f"account:{code}")
        merchant_ids[code] = account_id
        data.accounts.append(
            {
                "id": account_id,
                "organisation_id": organisation_id,
                "code": code,
                "name": name,
                "account_type": "merchant",
                "currency": currency,
                "external_ref": code.upper(),
                "settles_to_account_id": bank_ids[bank_code],
                "grace_days": 3,
                "settlement_delay_days": 3,
                "created_at": _ts(date(2025, 12, 1)),
            }
        )
        data.fee_contracts.append(
            {
                "id": stable_id(f"fee:{code}"),
                "account_id": account_id,
                "currency": currency,
                "fee_type": "percentage",
                "rate": FEE_RATE,
                "fixed_amount": None,
                "effective_from": date(2025, 1, 1),
                "effective_to": None,
                "created_at": _ts(date(2025, 12, 1)),
            }
        )
    return (
        {code: merchant_ids[code] for code in merchants},
        bank_ids,
    )


def _merchant_for(index: int, merchants: dict[str, str]) -> tuple[str, str]:
    if index % 23 == 0:
        return merchants["usd-cedar"], "USD"
    if index % 20 == 0:
        return merchants["eur-lyon"], "EUR"
    code = ("gbp-harbour", "gbp-moor", "gbp-wick", "gbp-quay")[index % 4]
    return merchants[code], "GBP"


def _clean_amount(index: int, currency: str, seed: int) -> Decimal:
    minor = 2_500 + ((index * 97 + seed) % 80_000)
    return money(Decimal(minor) / Decimal("100"), currency)


def _clean_population(data: Dataset, organisation_id: str, merchants: dict[str, str], count: int, seed: int) -> None:
    names = ("North Pier Ltd", "Aldgate Books", "Kentish Laundry", "Bristol Ceramics", "Sofia Retail")
    for index in range(count):
        account_id, currency = _merchant_for(index, merchants)
        bank_id = next(
            row["settles_to_account_id"] for row in data.accounts if row["id"] == account_id
        )
        amount = _clean_amount(index, currency, seed)
        fee = percent_fee(amount, FEE_RATE, currency)
        net = money(amount - fee, currency)
        traded = PERIOD_START + timedelta(days=index % 90)
        due = traded + timedelta(days=14)
        settled = traded + timedelta(days=2)
        banked = settled + timedelta(days=1)
        suffix = f"{index:06d}"
        invoice_id = stable_id(f"inv:{suffix}")
        payment_id = stable_id(f"pay:{suffix}")
        settlement_id = stable_id(f"stl:{suffix}")
        invoice = _invoice(
            invoice_id, organisation_id, account_id, f"INV-{suffix}", amount, traded, due, names[index % len(names)]
        )
        invoice["currency"] = currency
        data.invoices.append(invoice)
        data.invoice_lines.append(
            {
                "id": stable_id(f"inv-line:{suffix}"),
                "invoice_id": invoice_id,
                "line_number": 1,
                "description": "Goods and services",
                "amount": amount,
                "currency": currency,
            }
        )
        data.payments.append(
            _payment(
                payment_id,
                organisation_id,
                account_id,
                f"PAY-{suffix}",
                amount,
                traded,
                f"INV-{suffix}",
                currency,
            )
        )
        data.allocations.append(_allocation(stable_id(f"alloc:{suffix}"), payment_id, invoice_id, amount, currency, "explicit"))
        data.settlements.append(
            _settlement(
                settlement_id,
                organisation_id,
                account_id,
                f"STL-{suffix}",
                amount,
                fee,
                Decimal("0"),
                Decimal("0"),
                Decimal("0"),
                net,
                settled,
                f"STL-{suffix}",
                currency,
            )
        )
        data.settlement_lines.append(_capture_line(stable_id(f"stl-line:{suffix}"), settlement_id, payment_id, amount, currency))
        data.fees.append(_fee_row(stable_id(f"fee-row:{suffix}"), settlement_id, payment_id, account_id, currency, fee, fee, False))
        data.bank_transactions.append(
            _bank_credit(
                stable_id(f"bank:{suffix}"),
                organisation_id,
                bank_id,
                f"BNK-{suffix}",
                net,
                banked,
                f"STL-{suffix}",
                currency,
            )
        )


def _scenarios(data: Dataset, organisation_id: str, account_id: str, bank_id: str) -> None:
    def expect(scenario_id: str, root_cause: str, amount: str, revenue: bool, classification: str):
        data.expectations.append(
            {
                "scenario_id": scenario_id,
                "root_cause": root_cause,
                "amount_at_risk": amount,
                "counts_as_revenue_exposure": revenue,
                "classification": classification,
            }
        )

    def balanced(scenario: str, external: str, gross: str, paid_on: date, due: date, reference: str | None = None):
        amount = Decimal(gross)
        fee = percent_fee(amount, FEE_RATE, "GBP")
        net = money(amount - fee, "GBP")
        _linked(
            data, organisation_id, account_id, bank_id, scenario, external, amount, fee,
            Decimal("0"), Decimal("0"), Decimal("0"), net, paid_on, due, paid_on + timedelta(days=2),
            paid_on + timedelta(days=3), reference or external, bank_mode="single",
        )
        return fee, net

    # Fully reconciled control scenario.
    balanced("SCN-EXACT", "SCN-EXACT", "100.00", date(2026, 2, 2), date(2026, 2, 16))
    expect("SCN-EXACT", "none", "0.00", False, "matched")

    # Partial collection, but the cash that did arrive was settled and banked.
    _linked(
        data, organisation_id, account_id, bank_id, "SCN-PARTIAL", "SCN-PARTIAL",
        Decimal("150.00"), percent_fee(Decimal("150.00"), FEE_RATE, "GBP"),
        Decimal("0"), Decimal("0"), Decimal("0"), money(Decimal("150.00") - percent_fee(Decimal("150.00"), FEE_RATE, "GBP"), "GBP"),
        date(2026, 1, 20), date(2026, 2, 1), date(2026, 1, 22), date(2026, 1, 23),
        "SCN-PARTIAL", bank_mode="single", invoice_amount=Decimal("200.00"),
    )
    expect("SCN-PARTIAL", "underpayment", "50.00", True, "potential_exposure")

    _invoice_only(data, organisation_id, account_id, "SCN-MISSING", Decimal("500.00"), date(2026, 1, 10), date(2026, 2, 1))
    expect("SCN-MISSING", "missing_payment", "500.00", True, "potential_exposure")

    _invoice_only(data, organisation_id, account_id, "SCN-NOT-DUE", Decimal("300.00"), date(2026, 4, 10), date(2026, 5, 1))
    expect("SCN-NOT-DUE", "not_yet_due", "0.00", False, "timing_difference")

    _invoice_only(data, organisation_id, account_id, "SCN-CANCEL", Decimal("80.00"), date(2026, 1, 8), date(2026, 2, 1), status="cancelled")
    expect("SCN-CANCEL", "none", "0.00", False, "matched")

    # Three payments, one invoice.
    invoice_id = stable_id("scn:SCN-MULTI:invoice")
    data.invoices.append(_invoice(invoice_id, organisation_id, account_id, "SCN-MULTI", Decimal("300.00"), date(2026, 2, 1), date(2026, 2, 15), "Multi Pay Co", "SCN-MULTI"))
    data.invoice_lines.append({"id": stable_id("scn:SCN-MULTI:line"), "invoice_id": invoice_id, "line_number": 1, "description": "Milestone", "amount": Decimal("300.00"), "currency": "GBP"})
    for part, amount in enumerate(("100.00", "100.00", "100.00"), start=1):
        payment_id = stable_id(f"scn:SCN-MULTI:pay:{part}")
        paid = date(2026, 2, 1) + timedelta(days=part)
        data.payments.append(_payment(payment_id, organisation_id, account_id, f"SCN-MULTI-{part}", Decimal(amount), paid, "SCN-MULTI", "GBP", "SCN-MULTI"))
        data.allocations.append(_allocation(stable_id(f"scn:SCN-MULTI:alloc:{part}"), payment_id, invoice_id, Decimal(amount), "GBP", "explicit"))
        fee = percent_fee(Decimal(amount), FEE_RATE, "GBP")
        net = money(Decimal(amount) - fee, "GBP")
        settlement_id = stable_id(f"scn:SCN-MULTI:stl:{part}")
        data.settlements.append(_settlement(settlement_id, organisation_id, account_id, f"SCN-MULTI-STL-{part}", Decimal(amount), fee, Decimal("0"), Decimal("0"), Decimal("0"), net, paid + timedelta(days=2), f"SCN-MULTI-STL-{part}", "GBP", "SCN-MULTI"))
        data.settlement_lines.append(_capture_line(stable_id(f"scn:SCN-MULTI:line:{part}"), settlement_id, payment_id, Decimal(amount), "GBP"))
        data.fees.append(_fee_row(stable_id(f"scn:SCN-MULTI:fee:{part}"), settlement_id, payment_id, account_id, "GBP", fee, fee, False))
        data.bank_transactions.append(_bank_credit(stable_id(f"scn:SCN-MULTI:bank:{part}"), organisation_id, bank_id, f"SCN-MULTI-BNK-{part}", net, paid + timedelta(days=3), f"SCN-MULTI-STL-{part}", "GBP", "SCN-MULTI"))
    expect("SCN-MULTI", "none", "0.00", False, "matched")

    # One payment allocated across two invoices.
    shared = stable_id("scn:SCN-ALLOC:pay")
    data.payments.append(_payment(shared, organisation_id, account_id, "SCN-ALLOC-PAY", Decimal("250.00"), date(2026, 2, 4), None, "GBP", "SCN-ALLOC-SPLIT"))
    for label, amount in (("A", "100.00"), ("B", "150.00")):
        invoice_id = stable_id(f"scn:SCN-ALLOC:{label}")
        data.invoices.append(_invoice(invoice_id, organisation_id, account_id, f"SCN-ALLOC-{label}", Decimal(amount), date(2026, 2, 1), date(2026, 2, 20), "Split Ledger", "SCN-ALLOC-SPLIT"))
        data.invoice_lines.append({"id": stable_id(f"scn:SCN-ALLOC:line:{label}"), "invoice_id": invoice_id, "line_number": 1, "description": "Allocated", "amount": Decimal(amount), "currency": "GBP"})
        data.allocations.append(_allocation(stable_id(f"scn:SCN-ALLOC:alloc:{label}"), shared, invoice_id, Decimal(amount), "GBP", "explicit"))
    fee = percent_fee(Decimal("250.00"), FEE_RATE, "GBP")
    net = money(Decimal("250.00") - fee, "GBP")
    settlement_id = stable_id("scn:SCN-ALLOC:stl")
    data.settlements.append(_settlement(settlement_id, organisation_id, account_id, "SCN-ALLOC-STL", Decimal("250.00"), fee, Decimal("0"), Decimal("0"), Decimal("0"), net, date(2026, 2, 6), "SCN-ALLOC-STL", "GBP", "SCN-ALLOC-SPLIT"))
    data.settlement_lines.append(_capture_line(stable_id("scn:SCN-ALLOC:sline"), settlement_id, shared, Decimal("250.00"), "GBP"))
    data.fees.append(_fee_row(stable_id("scn:SCN-ALLOC:fee"), settlement_id, shared, account_id, "GBP", fee, fee, False))
    data.bank_transactions.append(_bank_credit(stable_id("scn:SCN-ALLOC:bank"), organisation_id, bank_id, "SCN-ALLOC-BNK", net, date(2026, 2, 7), "SCN-ALLOC-STL", "GBP", "SCN-ALLOC-SPLIT"))
    expect("SCN-ALLOC-SPLIT", "none", "0.00", False, "matched")

    # Overpayment. The extra £20 remains unallocated cash, not a loss.
    _linked(
        data, organisation_id, account_id, bank_id, "SCN-OVERPAY", "SCN-OVERPAY",
        Decimal("120.00"), percent_fee(Decimal("120.00"), FEE_RATE, "GBP"),
        Decimal("0"), Decimal("0"), Decimal("0"), money(Decimal("120") - percent_fee(Decimal("120"), FEE_RATE, "GBP"), "GBP"),
        date(2026, 2, 3), date(2026, 2, 18), date(2026, 2, 5), date(2026, 2, 6),
        "SCN-OVERPAY", bank_mode="single", invoice_amount=Decimal("100.00"),
    )
    expect("SCN-OVERPAY", "unallocated_payment", "0.00", False, "unknown_discrepancy")

    # Duplicate capture. Both are settled so this does not also become a missing settlement.
    _linked(
        data, organisation_id, account_id, bank_id, "SCN-DUP-PAY", "SCN-DUP-PAY",
        Decimal("60.00"), percent_fee(Decimal("60"), FEE_RATE, "GBP"),
        Decimal("0"), Decimal("0"), Decimal("0"), money(Decimal("60") - percent_fee(Decimal("60"), FEE_RATE, "GBP"), "GBP"),
        date(2026, 2, 8), date(2026, 2, 20), date(2026, 2, 10), date(2026, 2, 11),
        "SCN-DUP-PAY", bank_mode="single",
    )
    dup_payment = stable_id("scn:SCN-DUP-PAY:duplicate")
    data.payments.append(_payment(dup_payment, organisation_id, account_id, "SCN-DUP-PAY-2", Decimal("60.00"), date(2026, 2, 8), "SCN-DUP-PAY", "GBP", "SCN-DUP-PAY"))
    dup_fee = percent_fee(Decimal("60"), FEE_RATE, "GBP")
    dup_net = money(Decimal("60") - dup_fee, "GBP")
    dup_settlement = stable_id("scn:SCN-DUP-PAY:stl2")
    data.settlements.append(_settlement(dup_settlement, organisation_id, account_id, "SCN-DUP-PAY-STL-2", Decimal("60"), dup_fee, Decimal("0"), Decimal("0"), Decimal("0"), dup_net, date(2026, 2, 10), "SCN-DUP-PAY-STL-2", "GBP", "SCN-DUP-PAY"))
    data.settlement_lines.append(_capture_line(stable_id("scn:SCN-DUP-PAY:line2"), dup_settlement, dup_payment, Decimal("60"), "GBP"))
    data.fees.append(_fee_row(stable_id("scn:SCN-DUP-PAY:fee2"), dup_settlement, dup_payment, account_id, "GBP", dup_fee, dup_fee, False))
    data.bank_transactions.append(_bank_credit(stable_id("scn:SCN-DUP-PAY:bank2"), organisation_id, bank_id, "SCN-DUP-PAY-BNK-2", dup_net, date(2026, 2, 11), "SCN-DUP-PAY-STL-2", "GBP", "SCN-DUP-PAY"))
    expect("SCN-DUP-PAY", "duplicate_payment", "0.00", False, "potential_exposure")

    # Captured, settled, banked, and still not applied to an invoice.
    payment_id = stable_id("scn:SCN-UNALLOC:pay")
    data.payments.append(_payment(payment_id, organisation_id, account_id, "SCN-UNALLOC", Decimal("75.00"), date(2026, 2, 12), None, "GBP", "SCN-UNALLOC"))
    fee = percent_fee(Decimal("75"), FEE_RATE, "GBP")
    net = money(Decimal("75") - fee, "GBP")
    settlement_id = stable_id("scn:SCN-UNALLOC:stl")
    data.settlements.append(_settlement(settlement_id, organisation_id, account_id, "SCN-UNALLOC-STL", Decimal("75"), fee, Decimal("0"), Decimal("0"), Decimal("0"), net, date(2026, 2, 14), "SCN-UNALLOC-STL", "GBP", "SCN-UNALLOC"))
    data.settlement_lines.append(_capture_line(stable_id("scn:SCN-UNALLOC:line"), settlement_id, payment_id, Decimal("75"), "GBP"))
    data.fees.append(_fee_row(stable_id("scn:SCN-UNALLOC:fee"), settlement_id, payment_id, account_id, "GBP", fee, fee, False))
    data.bank_transactions.append(_bank_credit(stable_id("scn:SCN-UNALLOC:bank"), organisation_id, bank_id, "SCN-UNALLOC-BNK", net, date(2026, 2, 15), "SCN-UNALLOC-STL", "GBP", "SCN-UNALLOC"))
    expect("SCN-UNALLOC", "unallocated_payment", "0.00", False, "unknown_discrepancy")

    # The worked example. Fees and the refund are legitimate. £80 is not.
    parts = (Decimal("4000"), Decimal("3000"), Decimal("2000"), Decimal("1000"))
    payment_ids = []
    for index, amount in enumerate(parts, start=1):
        invoice_id = stable_id(f"scn:SCN-SHORT:inv:{index}")
        payment_id = stable_id(f"scn:SCN-SHORT:pay:{index}")
        payment_ids.append(payment_id)
        data.invoices.append(_invoice(invoice_id, organisation_id, account_id, f"SCN-SHORT-{index}", amount, date(2026, 3, 1), date(2026, 3, 15), "Shortfall Buyer", "SCN-SHORT"))
        data.invoice_lines.append({"id": stable_id(f"scn:SCN-SHORT:iline:{index}"), "invoice_id": invoice_id, "line_number": 1, "description": "Captured sale", "amount": amount, "currency": "GBP"})
        data.payments.append(_payment(payment_id, organisation_id, account_id, f"SCN-SHORT-PAY-{index}", amount, date(2026, 3, 1), f"SCN-SHORT-{index}", "GBP", "SCN-SHORT"))
        data.allocations.append(_allocation(stable_id(f"scn:SCN-SHORT:alloc:{index}"), payment_id, invoice_id, amount, "GBP", "explicit"))
    data.refunds.append(
        {
            "id": stable_id("scn:SCN-SHORT:refund"),
            "payment_id": payment_ids[-1],
            "account_id": account_id,
            "external_id": "SCN-SHORT-RFD",
            "currency": "GBP",
            "amount": Decimal("300.00"),
            "refund_date": date(2026, 3, 2),
            "reason": "Customer return",
            "scenario_id": "SCN-SHORT",
            "created_at": _ts(date(2026, 3, 2)),
        }
    )
    settlement_id = stable_id("scn:SCN-SHORT:stl")
    data.settlements.append(
        _settlement(
            settlement_id, organisation_id, account_id, "SCN-SHORT",
            Decimal("10000.00"), Decimal("200.00"), Decimal("300.00"), Decimal("0"), Decimal("0"),
            Decimal("9420.00"), date(2026, 3, 3), "SCN-SHORT", "GBP", "SCN-SHORT",
        )
    )
    for index, (payment_id, amount) in enumerate(zip(payment_ids, parts), start=1):
        data.settlement_lines.append(_capture_line(stable_id(f"scn:SCN-SHORT:sline:{index}"), settlement_id, payment_id, amount, "GBP"))
    data.fees.append(_fee_row(stable_id("scn:SCN-SHORT:fee"), settlement_id, payment_ids[0], account_id, "GBP", Decimal("200.00"), Decimal("200.00"), False))
    data.bank_transactions.append(_bank_credit(stable_id("scn:SCN-SHORT:bank"), organisation_id, bank_id, "SCN-SHORT-BNK", Decimal("9420.00"), date(2026, 3, 4), "SCN-SHORT", "GBP", "SCN-SHORT"))
    expect("SCN-SHORT", "unexplained_shortfall", "80.00", True, "potential_exposure")

    # Contract is 2 percent (£20). The acquirer kept £35. The bank received the reduced net.
    _linked(
        data, organisation_id, account_id, bank_id, "SCN-EXCESS-FEE", "SCN-EXCESS-FEE",
        Decimal("1000.00"), Decimal("35.00"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("965.00"),
        date(2026, 3, 5), date(2026, 3, 19), date(2026, 3, 7), date(2026, 3, 8),
        "SCN-EXCESS-FEE", bank_mode="single", contractual_fee=Decimal("20.00"), excess=True,
    )
    expect("SCN-EXCESS-FEE", "excess_fee", "15.00", True, "potential_exposure")

    _payment_only(data, organisation_id, account_id, "SCN-DELAY", Decimal("500.00"), date(2026, 4, 14), with_invoice=True, due=date(2026, 4, 28))
    expect("SCN-DELAY", "settlement_delay", "0.00", False, "timing_difference")

    _payment_only(data, organisation_id, account_id, "SCN-UNSETTLED", Decimal("800.00"), date(2026, 3, 1), with_invoice=True, due=date(2026, 3, 15))
    expect("SCN-UNSETTLED", "missing_settlement", "784.00", True, "potential_exposure")

    _linked(
        data, organisation_id, account_id, bank_id, "SCN-REFUND", "SCN-REFUND",
        Decimal("1000.00"), Decimal("20.00"), Decimal("300.00"), Decimal("0"), Decimal("0"), Decimal("680.00"),
        date(2026, 3, 6), date(2026, 3, 20), date(2026, 3, 8), date(2026, 3, 9),
        "SCN-REFUND", bank_mode="single",
    )
    data.refunds.append(
        {
            "id": stable_id("scn:SCN-REFUND:refund"),
            "payment_id": stable_id("scn:SCN-REFUND:pay"),
            "account_id": account_id,
            "external_id": "SCN-REFUND-RFD",
            "currency": "GBP",
            "amount": Decimal("300.00"),
            "refund_date": date(2026, 3, 7),
            "reason": "Agreed refund",
            "scenario_id": "SCN-REFUND",
            "created_at": _ts(date(2026, 3, 7)),
        }
    )
    expect("SCN-REFUND", "none", "0.00", False, "matched")

    _linked(
        data, organisation_id, account_id, bank_id, "SCN-CHARGEBACK", "SCN-CHARGEBACK",
        Decimal("400.00"), Decimal("8.00"), Decimal("0"), Decimal("50.00"), Decimal("0"), Decimal("342.00"),
        date(2026, 3, 4), date(2026, 3, 18), date(2026, 3, 6), date(2026, 3, 7),
        "SCN-CHARGEBACK", bank_mode="single",
    )
    data.chargebacks.append(
        {
            "id": stable_id("scn:SCN-CHARGEBACK:cb"),
            "payment_id": stable_id("scn:SCN-CHARGEBACK:pay"),
            "account_id": account_id,
            "external_id": "SCN-CHARGEBACK-CB",
            "currency": "GBP",
            "amount": Decimal("50.00"),
            "chargeback_date": date(2026, 3, 6),
            "reason_code": "10.4",
            "status": "open",
            "scenario_id": "SCN-CHARGEBACK",
            "created_at": _ts(date(2026, 3, 6)),
        }
    )
    expect("SCN-CHARGEBACK", "chargeback", "0.00", False, "legitimate_adjustment")

    _linked(
        data, organisation_id, account_id, bank_id, "SCN-SPLIT-BANK", "SCN-SPLIT-BANK",
        Decimal("1000.00"), Decimal("20.00"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("980.00"),
        date(2026, 3, 5), date(2026, 3, 19), date(2026, 3, 7), date(2026, 3, 8),
        "SCN-SPLIT-BANK", bank_mode="split",
    )
    expect("SCN-SPLIT-BANK", "none", "0.00", False, "matched")

    # Two settlements, one bank credit. References are shared on purpose.
    for label, amount in (("A", Decimal("200.00")), ("B", Decimal("300.00"))):
        fee = percent_fee(amount, FEE_RATE, "GBP")
        net = money(amount - fee, "GBP")
        _linked(
            data, organisation_id, account_id, bank_id, "SCN-COMBINED", f"SCN-COMBINED-{label}",
            amount, fee, Decimal("0"), Decimal("0"), Decimal("0"), net,
            date(2026, 3, 9), date(2026, 3, 23), date(2026, 3, 11), date(2026, 3, 12),
            "SCN-COMBINED", bank_mode="none",
        )
    combined_net = money(
        (Decimal("200") - percent_fee(Decimal("200"), FEE_RATE, "GBP"))
        + (Decimal("300") - percent_fee(Decimal("300"), FEE_RATE, "GBP")),
        "GBP",
    )
    data.bank_transactions.append(
        _bank_credit(stable_id("scn:SCN-COMBINED:bank"), organisation_id, bank_id, "SCN-COMBINED-BNK", combined_net, date(2026, 3, 12), "SCN-COMBINED", "GBP", "SCN-COMBINED")
    )
    expect("SCN-COMBINED", "none", "0.00", False, "matched")

    _linked(
        data, organisation_id, account_id, bank_id, "SCN-MISSING-BANK", "SCN-NOBANK",
        Decimal("153.06"), percent_fee(Decimal("153.06"), FEE_RATE, "GBP"),
        Decimal("0"), Decimal("0"), Decimal("0"), money(Decimal("153.06") - percent_fee(Decimal("153.06"), FEE_RATE, "GBP"), "GBP"),
        date(2026, 3, 1), date(2026, 3, 15), date(2026, 3, 3), date(2026, 3, 4),
        "SCN-NOBANK", bank_mode="none",
    )
    missing_net = money(Decimal("153.06") - percent_fee(Decimal("153.06"), FEE_RATE, "GBP"), "GBP")
    expect("SCN-MISSING-BANK", "missing_bank_credit", format(missing_net, "f"), True, "potential_exposure")

    _linked(
        data, organisation_id, account_id, bank_id, "SCN-DUP-BANK", "SCN-DUP-BANK",
        Decimal("150.00"), percent_fee(Decimal("150"), FEE_RATE, "GBP"),
        Decimal("0"), Decimal("0"), Decimal("0"), money(Decimal("150") - percent_fee(Decimal("150"), FEE_RATE, "GBP"), "GBP"),
        date(2026, 3, 2), date(2026, 3, 16), date(2026, 3, 4), date(2026, 3, 5),
        "SCN-DUP-BANK", bank_mode="duplicate",
    )
    expect("SCN-DUP-BANK", "duplicate_bank_record", "0.00", False, "unknown_discrepancy")

    data.bank_transactions.append(
        _bank_credit(stable_id("scn:SCN-UNALLOC-BANK:bank"), organisation_id, bank_id, "SCN-UNALLOC-BANK", Decimal("75.00"), date(2026, 3, 8), "UNKNOWN-CREDIT", "GBP", "SCN-UNALLOC-BANK")
    )
    expect("SCN-UNALLOC-BANK", "unallocated_bank_credit", "0.00", False, "unknown_discrepancy")

    _linked(
        data, organisation_id, account_id, bank_id, "SCN-LATE-BANK", "SCN-LATE-BANK",
        Decimal("90.00"), percent_fee(Decimal("90"), FEE_RATE, "GBP"),
        Decimal("0"), Decimal("0"), Decimal("0"), money(Decimal("90") - percent_fee(Decimal("90"), FEE_RATE, "GBP"), "GBP"),
        date(2026, 3, 1), date(2026, 3, 15), date(2026, 3, 3), date(2026, 3, 20),
        "SCN-LATE-BANK", bank_mode="single",
    )
    expect("SCN-LATE-BANK", "none", "0.00", False, "matched")

    # Two invoices and two payments with the same amount and no reference.
    for label in ("A", "B"):
        invoice_id = stable_id(f"scn:SCN-AMBIGUOUS:inv:{label}")
        payment_id = stable_id(f"scn:SCN-AMBIGUOUS:pay:{label}")
        data.invoices.append(_invoice(invoice_id, organisation_id, account_id, f"SCN-AMBIG-{label}", Decimal("42.42"), date(2026, 2, 1), date(2026, 2, 20), "Ambiguous Buyer", "SCN-AMBIGUOUS"))
        data.invoice_lines.append({"id": stable_id(f"scn:SCN-AMBIGUOUS:iline:{label}"), "invoice_id": invoice_id, "line_number": 1, "description": "Unreferenced", "amount": Decimal("42.42"), "currency": "GBP"})
        paid = date(2026, 2, 10) if label == "A" else date(2026, 2, 11)
        data.payments.append(_payment(payment_id, organisation_id, account_id, f"SCN-AMBIG-{label}", Decimal("42.42"), paid, None, "GBP", "SCN-AMBIGUOUS"))
        fee = percent_fee(Decimal("42.42"), FEE_RATE, "GBP")
        net = money(Decimal("42.42") - fee, "GBP")
        settlement_id = stable_id(f"scn:SCN-AMBIGUOUS:stl:{label}")
        data.settlements.append(_settlement(settlement_id, organisation_id, account_id, f"SCN-AMBIG-STL-{label}", Decimal("42.42"), fee, Decimal("0"), Decimal("0"), Decimal("0"), net, paid + timedelta(days=2), f"SCN-AMBIG-STL-{label}", "GBP", "SCN-AMBIGUOUS"))
        data.settlement_lines.append(_capture_line(stable_id(f"scn:SCN-AMBIGUOUS:sline:{label}"), settlement_id, payment_id, Decimal("42.42"), "GBP"))
        data.fees.append(_fee_row(stable_id(f"scn:SCN-AMBIGUOUS:fee:{label}"), settlement_id, payment_id, account_id, "GBP", fee, fee, False))
        data.bank_transactions.append(_bank_credit(stable_id(f"scn:SCN-AMBIGUOUS:bank:{label}"), organisation_id, bank_id, f"SCN-AMBIG-BNK-{label}", net, paid + timedelta(days=3), f"SCN-AMBIG-STL-{label}", "GBP", "SCN-AMBIGUOUS"))
    expect("SCN-AMBIGUOUS", "ambiguous_match", "0.00", False, "unknown_discrepancy")
    expect("SCN-BAL-GAP", "balance_equation", "50.00", False, "unknown_discrepancy")


def _balances(data: Dataset, banks: dict[str, str]) -> None:
    """One broken GBP statement day, and balanced statements for the other accounts.

    The recorded GBP close is £50 under the cleared movement. That variance is
    a control break. It is not assigned to a payment.
    """
    for code, account_id in banks.items():
        currency = "GBP" if code == "bank-gbp" else "EUR" if code == "bank-eur" else "USD"
        day = date(2026, 3, 15)
        movement = Decimal("0")
        for txn in data.bank_transactions:
            if txn["account_id"] != account_id or txn["value_date"] != day or txn["posting_status"] != "cleared":
                continue
            signed = txn["amount"] if txn["direction"] == "credit" else -txn["amount"]
            movement += signed
        opening = money(Decimal("1000.00"), currency)
        expected = money(opening + movement, currency)
        recorded = expected if code != "bank-gbp" else money(expected - Decimal("50.00"), currency)
        data.balances.append(
            {
                "id": stable_id(f"balance:{code}"),
                "account_id": account_id,
                "currency": currency,
                "statement_date": day,
                "opening_balance": opening,
                "closing_balance": recorded,
                "sequence_number": 1,
                "source_external_id": f"STMT-{code}-20260315",
                "scenario_id": "SCN-BAL-GAP" if code == "bank-gbp" else None,
                "created_at": _ts(day),
            }
        )


def _fx_and_trades(data: Dataset, organisation_id: str) -> None:
    data.exchange_rates.extend(
        [
            {
                "id": stable_id("fx:gbp-usd"),
                "base_currency": "GBP",
                "quote_currency": "USD",
                "rate": Decimal("1.27000000"),
                "rate_date": date(2026, 3, 31),
                "source": "synthetic-reference",
                "rounding_rule": "HALF_EVEN",
                "created_at": _ts(date(2026, 3, 31)),
            },
            {
                "id": stable_id("fx:gbp-eur"),
                "base_currency": "GBP",
                "quote_currency": "EUR",
                "rate": Decimal("1.17000000"),
                "rate_date": date(2026, 3, 31),
                "source": "synthetic-reference",
                "rounding_rule": "HALF_EVEN",
                "created_at": _ts(date(2026, 3, 31)),
            },
        ]
    )
    instruments = [
        ("EQ-ACME", "Acme Ordinary", "equity", "GBP"),
        ("FX-EURUSD", "EUR/USD Spot", "fx", "USD"),
        ("BOND-UK10", "UK 10 Year", "bond", "GBP"),
        ("CMD-BRT", "Brent Future", "commodity", "USD"),
    ]
    instrument_ids = {}
    for code, name, asset_class, currency in instruments:
        instrument_ids[code] = stable_id(f"instrument:{code}")
        data.instruments.append(
            {"id": instrument_ids[code], "code": code, "name": name, "asset_class": asset_class, "currency": currency}
        )
    counterparties = [("CP-NORTH", "Northshore Markets", "GB"), ("CP-HARBOUR", "Harbour Clearing", "GB"), ("CP-EAST", "Eastbridge SA", "FR")]
    counterparty_ids = {}
    for code, name, country in counterparties:
        counterparty_ids[code] = stable_id(f"counterparty:{code}")
        data.counterparties.append({"id": counterparty_ids[code], "code": code, "name": name, "country": country})

    for index in range(180):
        instrument = instruments[index % len(instruments)]
        counterparty = counterparties[index % len(counterparties)]
        currency = instrument[3]
        quantity = Decimal(10 + (index % 25))
        price = money(Decimal(20 + (index % 40)) + Decimal("0.25"), currency)
        notional = money(quantity * price, currency)
        fees = money(Decimal("12.50"), currency)
        trade_day = date(2026, 1, 6) + timedelta(days=index % 80)
        settle_day = trade_day + timedelta(days=2)
        if index % 17 == 0:
            status = "failed"
            fail_reason = "Counterparty failed to deliver"
            settlement_status = "failed"
            actual_settle = None
        elif index % 19 == 0:
            status = "delayed"
            fail_reason = None
            settlement_status = "delayed"
            actual_settle = None
            settle_day = date(2026, 4, 28)
        else:
            status = "settled"
            fail_reason = None
            settlement_status = "settled"
            actual_settle = settle_day
        trade_id = stable_id(f"trade:{index}")
        data.trades.append(
            {
                "id": trade_id,
                "organisation_id": organisation_id,
                "external_id": f"TRD-{index:04d}",
                "instrument_id": instrument_ids[instrument[0]],
                "counterparty_id": counterparty_ids[counterparty[0]],
                "trade_date": trade_day,
                "settlement_date": settle_day,
                "quantity": quantity,
                "price": price,
                "currency": currency,
                "notional": notional,
                "fees": fees,
                "status": status,
                "scenario_id": "SCN-TRADE" if status != "settled" else None,
                "created_at": _ts(trade_day),
            }
        )
        data.trade_settlements.append(
            {
                "id": stable_id(f"trade-stl:{index}"),
                "trade_id": trade_id,
                "external_id": f"TRS-{index:04d}",
                "settlement_date": actual_settle,
                "currency": currency,
                "amount": notional,
                "status": settlement_status,
                "fail_reason": fail_reason,
                "created_at": _ts(trade_day),
            }
        )


def _linked(
    data, organisation_id, account_id, bank_id, scenario, external, gross, fee, refund, chargeback, adjustment, net,
    paid_on, due, settled_on, banked_on, reference, bank_mode, invoice_amount=None, contractual_fee=None, excess=False,
):
    invoice_total = gross if invoice_amount is None else invoice_amount
    invoice_id = stable_id(f"scn:{scenario}:{external}:invoice")
    payment_id = stable_id(f"scn:{scenario}:pay") if scenario != "SCN-COMBINED" else stable_id(f"scn:{scenario}:{external}:pay")
    if scenario == "SCN-COMBINED":
        payment_id = stable_id(f"scn:{scenario}:{external}:pay")
        invoice_id = stable_id(f"scn:{scenario}:{external}:invoice")
    data.invoices.append(_invoice(invoice_id, organisation_id, account_id, external if scenario != "SCN-COMBINED" else external, invoice_total, paid_on, due, scenario.replace("SCN-", "Scenario "), scenario if scenario != "SCN-COMBINED" else "SCN-COMBINED"))
    data.invoice_lines.append({"id": stable_id(f"scn:{scenario}:{external}:iline"), "invoice_id": invoice_id, "line_number": 1, "description": scenario, "amount": invoice_total, "currency": "GBP"})
    applied = min(gross, invoice_total)
    data.payments.append(_payment(payment_id, organisation_id, account_id, f"{external}-PAY", gross, paid_on, external if invoice_amount is None or applied == invoice_total else external, "GBP", scenario if scenario != "SCN-COMBINED" else "SCN-COMBINED"))
    # Combined settlements share a payout reference but each invoice external id is the reference for its own payment.
    if scenario == "SCN-COMBINED":
        data.payments[-1]["invoice_reference"] = external
    elif invoice_amount is not None and applied != gross:
        data.payments[-1]["invoice_reference"] = external
        data.allocations.append(_allocation(stable_id(f"scn:{scenario}:{external}:alloc"), payment_id, invoice_id, applied, "GBP", "explicit"))
    else:
        data.payments[-1]["invoice_reference"] = external
        data.allocations.append(_allocation(stable_id(f"scn:{scenario}:{external}:alloc"), payment_id, invoice_id, applied, "GBP", "explicit"))
    if scenario != "SCN-COMBINED" and not (invoice_amount is not None and applied != gross):
        pass
    settlement_id = stable_id(f"scn:{scenario}:{external}:stl")
    data.settlements.append(_settlement(settlement_id, organisation_id, account_id, external if scenario != "SCN-SPLIT-BANK" else external, gross, fee, refund, chargeback, adjustment, net, settled_on, reference, "GBP", scenario if scenario != "SCN-COMBINED" else "SCN-COMBINED"))
    data.settlement_lines.append(_capture_line(stable_id(f"scn:{scenario}:{external}:sline"), settlement_id, payment_id, gross, "GBP"))
    contractual = fee if contractual_fee is None else contractual_fee
    data.fees.append(_fee_row(stable_id(f"scn:{scenario}:{external}:fee"), settlement_id, payment_id, account_id, "GBP", fee, contractual, excess))
    if bank_mode == "single":
        data.bank_transactions.append(_bank_credit(stable_id(f"scn:{scenario}:{external}:bank"), organisation_id, bank_id, f"{external}-BNK", net, banked_on, reference, "GBP", scenario))
    elif bank_mode == "split":
        first = money(Decimal("500.00"), "GBP")
        second = money(net - first, "GBP")
        data.bank_transactions.append(_bank_credit(stable_id(f"scn:{scenario}:bank:1"), organisation_id, bank_id, f"{external}-BNK-1", first, banked_on, reference, "GBP", scenario))
        data.bank_transactions.append(_bank_credit(stable_id(f"scn:{scenario}:bank:2"), organisation_id, bank_id, f"{external}-BNK-2", second, banked_on, reference, "GBP", scenario))
    elif bank_mode == "duplicate":
        data.bank_transactions.append(_bank_credit(stable_id(f"scn:{scenario}:bank:1"), organisation_id, bank_id, f"{external}-BNK-1", net, banked_on, reference, "GBP", scenario))
        data.bank_transactions.append(_bank_credit(stable_id(f"scn:{scenario}:bank:2"), organisation_id, bank_id, f"{external}-BNK-2", net, banked_on, reference, "GBP", scenario))


def _invoice_only(data, organisation_id, account_id, scenario, amount, issued, due, status="issued"):
    invoice_id = stable_id(f"scn:{scenario}:invoice")
    data.invoices.append(_invoice(invoice_id, organisation_id, account_id, scenario, amount, issued, due, scenario, scenario, status))
    data.invoice_lines.append({"id": stable_id(f"scn:{scenario}:iline"), "invoice_id": invoice_id, "line_number": 1, "description": scenario, "amount": amount, "currency": "GBP"})


def _payment_only(data, organisation_id, account_id, scenario, amount, paid_on, with_invoice, due):
    payment_id = stable_id(f"scn:{scenario}:pay")
    invoice_external = scenario
    data.payments.append(_payment(payment_id, organisation_id, account_id, f"{scenario}-PAY", amount, paid_on, invoice_external if with_invoice else None, "GBP", scenario))
    if with_invoice:
        invoice_id = stable_id(f"scn:{scenario}:invoice")
        data.invoices.append(_invoice(invoice_id, organisation_id, account_id, invoice_external, amount, paid_on, due, scenario, scenario))
        data.invoice_lines.append({"id": stable_id(f"scn:{scenario}:iline"), "invoice_id": invoice_id, "line_number": 1, "description": scenario, "amount": amount, "currency": "GBP"})
        data.allocations.append(_allocation(stable_id(f"scn:{scenario}:alloc"), payment_id, invoice_id, amount, "GBP", "explicit"))


def _invoice(invoice_id, organisation_id, account_id, external, amount, issued, due, counterparty, scenario=None, status="issued", currency="GBP"):
    return {
        "id": invoice_id,
        "organisation_id": organisation_id,
        "account_id": account_id,
        "batch_id": None,
        "raw_record_id": None,
        "migration_run_id": None,
        "external_id": external,
        "currency": currency,
        "amount": amount,
        "tax_amount": Decimal("0.00"),
        "issue_date": issued,
        "due_date": due,
        "grace_days": 3,
        "status": status,
        "counterparty_name": counterparty,
        "description": "Synthetic invoice",
        "scenario_id": scenario,
        "created_at": _ts(issued),
    }


def _payment(payment_id, organisation_id, account_id, external, amount, paid_on, reference, currency, scenario=None, status="captured"):
    return {
        "id": payment_id,
        "organisation_id": organisation_id,
        "account_id": account_id,
        "batch_id": None,
        "raw_record_id": None,
        "migration_run_id": None,
        "external_id": external,
        "currency": currency,
        "amount": amount,
        "transaction_date": paid_on,
        "transaction_timestamp": _ts(paid_on),
        "invoice_reference": reference,
        "status": status,
        "method": "card",
        "scenario_id": scenario,
        "created_at": _ts(paid_on),
    }


def _allocation(allocation_id, payment_id, invoice_id, amount, currency, source):
    return {
        "id": allocation_id,
        "payment_id": payment_id,
        "invoice_id": invoice_id,
        "amount": amount,
        "currency": currency,
        "allocation_source": source,
        "reconciliation_run_id": None,
        "created_at": _ts(date(2026, 1, 1)),
    }


def _settlement(settlement_id, organisation_id, account_id, external, gross, fee, refund, chargeback, adjustment, net, settled_on, reference, currency, scenario=None, status="settled"):
    return {
        "id": settlement_id,
        "organisation_id": organisation_id,
        "account_id": account_id,
        "batch_id": None,
        "raw_record_id": None,
        "external_id": external,
        "currency": currency,
        "gross_amount": gross,
        "fee_amount": fee,
        "refund_amount": refund,
        "chargeback_amount": chargeback,
        "adjustment_amount": adjustment,
        "net_amount": net,
        "settlement_date": settled_on,
        "payout_reference": reference,
        "status": status,
        "scenario_id": scenario,
        "created_at": _ts(settled_on),
    }


def _capture_line(line_id, settlement_id, payment_id, amount, currency):
    return {
        "id": line_id,
        "settlement_id": settlement_id,
        "payment_id": payment_id,
        "component_type": "capture",
        "amount": amount,
        "currency": currency,
        "external_reference": None,
    }


def _fee_row(fee_id, settlement_id, payment_id, account_id, currency, amount, contractual, excess):
    return {
        "id": fee_id,
        "settlement_id": settlement_id,
        "payment_id": payment_id,
        "account_id": account_id,
        "currency": currency,
        "amount": amount,
        "contractual_amount": contractual,
        "rate_applied": FEE_RATE,
        "fee_code": "mdr",
        "is_excess": excess,
        "created_at": _ts(date(2026, 1, 1)),
    }


def _bank_credit(txn_id, organisation_id, account_id, external, amount, value_date, reference, currency, scenario=None):
    return {
        "id": txn_id,
        "organisation_id": organisation_id,
        "account_id": account_id,
        "batch_id": None,
        "raw_record_id": None,
        "external_id": external,
        "currency": currency,
        "direction": "credit",
        "amount": amount,
        "value_date": value_date,
        "booking_date": value_date,
        "reference": reference,
        "description": "Synthetic payout",
        "posting_status": "cleared",
        "scenario_id": scenario,
        "created_at": _ts(value_date),
    }
