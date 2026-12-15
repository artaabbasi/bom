"""Append-only audit events; preserve existing business data."""
from alembic import op
from app.models import AuditEvent

revision = '002'
down_revision = '001'

def upgrade():
    bind = op.get_bind()
    AuditEvent.__table__.create(bind, checkfirst=True)
    if bind.dialect.name == 'sqlite':
        for operation in ('UPDATE', 'DELETE'):
            op.execute(f"CREATE TRIGGER IF NOT EXISTS audit_no_{operation.lower()} BEFORE {operation} ON audit_events BEGIN SELECT RAISE(ABORT, 'audit events are append-only'); END")
    elif bind.dialect.name == 'postgresql':
        op.execute("CREATE OR REPLACE FUNCTION prevent_audit_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'audit events are append-only'; END; $$")
        op.execute('CREATE TRIGGER audit_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_events FOR EACH STATEMENT EXECUTE FUNCTION prevent_audit_mutation()')

def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute('DROP TRIGGER IF EXISTS audit_immutable ON audit_events')
        op.execute('DROP FUNCTION IF EXISTS prevent_audit_mutation()')
    elif bind.dialect.name == 'sqlite':
        op.execute('DROP TRIGGER IF EXISTS audit_no_update')
        op.execute('DROP TRIGGER IF EXISTS audit_no_delete')
    AuditEvent.__table__.drop(bind)
