"""Initial schema.

Tables, keys, and indexes come from the SQLAlchemy metadata so the migration
cannot drift from the models. Audit tables are then made append-only in the database.
"""

from alembic import op

from app.models import Base

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind())
    op.execute(
        """
        CREATE OR REPLACE FUNCTION regledger_reject_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'append-only table % cannot be updated or deleted', TG_TABLE_NAME;
        END;
        $$;

        CREATE TRIGGER audit_events_append_only
        BEFORE UPDATE OR DELETE ON audit_events
        FOR EACH ROW EXECUTE FUNCTION regledger_reject_mutation();

        CREATE TRIGGER exception_status_history_append_only
        BEFORE UPDATE OR DELETE ON exception_status_history
        FOR EACH ROW EXECUTE FUNCTION regledger_reject_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS exception_status_history_append_only ON exception_status_history")
    op.execute("DROP TRIGGER IF EXISTS audit_events_append_only ON audit_events")
    op.execute("DROP FUNCTION IF EXISTS regledger_reject_mutation()")
    Base.metadata.drop_all(bind=op.get_bind())
