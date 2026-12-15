from alembic import op
from app.models import ProductionReport

revision = '003'
down_revision = '002'

def upgrade():
    ProductionReport.__table__.create(op.get_bind(), checkfirst=True)

def downgrade():
    ProductionReport.__table__.drop(op.get_bind())
