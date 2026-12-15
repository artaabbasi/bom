from alembic import op
from sqlalchemy import inspect, Column, Date
revision='004'
down_revision='003'

def upgrade():
    if 'due_date' not in {column['name'] for column in inspect(op.get_bind()).get_columns('production_reports')}:
        op.add_column('production_reports',Column('due_date',Date(),nullable=True))

def downgrade():
    op.drop_column('production_reports','due_date')
