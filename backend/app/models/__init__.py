"""Import every model so metadata and Alembic see the full schema."""

from app.database import Base

from app.models.financial import (  # noqa: F401
    AccountingAdjustment,
    BankBalanceSnapshot,
    BankTransaction,
    Chargeback,
    ExchangeRate,
    FeeContract,
    FinancialAccount,
    Invoice,
    InvoiceLine,
    Payment,
    PaymentAllocation,
    ProcessingFee,
    Refund,
    Settlement,
    SettlementLine,
)
from app.models.identity import Organisation, Role, User, UserRole  # noqa: F401
from app.models.ingestion import (  # noqa: F401
    DataSource,
    IngestionBatch,
    MappingProfile,
    RawRecord,
    RejectedRecord,
    SourceFile,
    ValidationResult,
)
from app.models.operations import (  # noqa: F401
    AppSetting,
    Counterparty,
    Instrument,
    MigrationRun,
    ReportingRun,
    TradeRecord,
    TradeSettlement,
)
from app.models.reconciliation import (  # noqa: F401
    AuditEvent,
    ExceptionComment,
    ExceptionEvidence,
    ExceptionStatusHistory,
    ReconciliationException,
    ReconciliationMatch,
    ReconciliationMatchMember,
    ReconciliationRule,
    ReconciliationRun,
)
