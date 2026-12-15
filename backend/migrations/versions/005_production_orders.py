"""Persist editable multi-product orders without modifying legacy report snapshots."""
from alembic import op
from app.models import ProductionOrder
revision = '005'
down_revision = '004'

def upgrade():
    ProductionOrder.__table__.create(op.get_bind(), checkfirst=True)

def downgrade():
    ProductionOrder.__table__.drop(op.get_bind())
