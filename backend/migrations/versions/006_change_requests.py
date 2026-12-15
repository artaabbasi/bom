"""Persistent catalog review workflow and staged files."""
from alembic import op
from app.models import ChangeRequest, ChangeEvent, ChangeUpload
revision = '006'
down_revision = '005'

def upgrade():
    for model in (ChangeRequest, ChangeEvent, ChangeUpload):
        model.__table__.create(op.get_bind(), checkfirst=True)

def downgrade():
    for model in (ChangeUpload, ChangeEvent, ChangeRequest):
        model.__table__.drop(op.get_bind())
