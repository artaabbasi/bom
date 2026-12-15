from datetime import datetime, timezone, date
from decimal import Decimal
from sqlalchemy import ForeignKey, String, Numeric, UniqueConstraint, CheckConstraint, DateTime, Date, JSON, Index, LargeBinary
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base

class User(Base):
    __tablename__ = 'users'
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    password: Mapped[str]
    role: Mapped[str]
class Token(Base):
    __tablename__ = 'tokens'
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id'))
    expires: Mapped[float]
class Category(Base):
    __tablename__ = 'categories'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    parent_id: Mapped[int | None] = mapped_column(ForeignKey('categories.id'), index=True)
class Part(Base):
    __tablename__ = 'parts'
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str]
    description: Mapped[str] = mapped_column(default='')
    unit: Mapped[str] = mapped_column(default='عدد')
    supply: Mapped[str] = mapped_column(default='BUY')
    active: Mapped[bool] = mapped_column(default=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey('categories.id'), index=True)
    created: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc))
    updated: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
class BOMLine(Base):
    __tablename__ = 'bom_lines'
    __table_args__ = (UniqueConstraint('parent_part_id','component_part_id'), CheckConstraint('quantity > 0'))
    id: Mapped[int] = mapped_column(primary_key=True)
    parent_part_id: Mapped[int] = mapped_column(ForeignKey('parts.id'), index=True)
    component_part_id: Mapped[int] = mapped_column(ForeignKey('parts.id'), index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(38,18))
    note: Mapped[str] = mapped_column(default='')
class Document(Base):
    __tablename__ = 'documents'
    id: Mapped[int] = mapped_column(primary_key=True)
    part_id: Mapped[int] = mapped_column(ForeignKey('parts.id'), index=True)
    title: Mapped[str]
    kind: Mapped[str]
    original: Mapped[str]
    key: Mapped[str]
    size: Mapped[int]
    drawing: Mapped[str] = mapped_column(default='')
    revision: Mapped[str] = mapped_column(default='')
    uploaded: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc))

class AuditEvent(Base):
    __tablename__ = 'audit_events'
    __table_args__ = (Index('ix_audit_entity', 'entity_type', 'entity_id', 'id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    actor_id: Mapped[int | None]
    username: Mapped[str] = mapped_column(String(100), index=True)
    role: Mapped[str] = mapped_column(String(30))
    action: Mapped[str] = mapped_column(String(40), index=True)
    entity_type: Mapped[str] = mapped_column(String(30), index=True)
    entity_id: Mapped[str] = mapped_column(String(100), default='')
    entity_label: Mapped[str] = mapped_column(String(500), default='')
    part_ids: Mapped[list] = mapped_column(JSON, default=list)
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)
    changed_fields: Mapped[list] = mapped_column(JSON, default=list)
    ip_address: Mapped[str] = mapped_column(String(64), default='')
    user_agent: Mapped[str] = mapped_column(String(2048), default='')
    device_id: Mapped[str] = mapped_column(String(100), default='')
    request_id: Mapped[str] = mapped_column(String(36), default='')
    method: Mapped[str] = mapped_column(String(10), default='')
    path: Mapped[str] = mapped_column(String(500), default='')
    source: Mapped[str] = mapped_column(String(20), default='system')
    details: Mapped[dict] = mapped_column(JSON, default=dict)

class ProductionReport(Base):
    __tablename__ = 'production_reports'
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    actor_id: Mapped[int] = mapped_column(index=True)
    username: Mapped[str] = mapped_column(String(100))
    part_id: Mapped[int] = mapped_column(index=True)
    part_code: Mapped[str] = mapped_column(String(100))
    part_name: Mapped[str] = mapped_column(String(300))
    quantity: Mapped[str] = mapped_column(String(200))
    customer_name: Mapped[str] = mapped_column(String(200), default='')
    order_number: Mapped[str] = mapped_column(String(100), default='')
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(default='')
    incomplete: Mapped[bool] = mapped_column(default=False)
    result: Mapped[dict] = mapped_column(JSON)
    content: Mapped[bytes] = mapped_column(LargeBinary, default=b'')

class ProductionOrder(Base):
    __tablename__ = 'production_orders'
    id: Mapped[int] = mapped_column(primary_key=True)
    order_number: Mapped[str] = mapped_column(String(100), unique=True)
    customer_name: Mapped[str] = mapped_column(String(200), default='')
    title: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str] = mapped_column(default='')
    actor_id: Mapped[int] = mapped_column(index=True)
    username: Mapped[str] = mapped_column(String(100))
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    stages: Mapped[list] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    content: Mapped[bytes] = mapped_column(LargeBinary, default=b'')

class ChangeRequest(Base):
    __tablename__ = 'change_requests'
    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(20))
    entity_id: Mapped[int | None]
    owner_id: Mapped[int] = mapped_column(ForeignKey('users.id'), index=True)
    owner_name: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), default='draft', index=True)
    version: Mapped[int] = mapped_column(default=1)
    before: Mapped[dict | None] = mapped_column(JSON)
    payload: Mapped[dict] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(default='')
    review_note: Mapped[str] = mapped_column(default='')
    reviewer_id: Mapped[int | None]
    reviewer_name: Mapped[str] = mapped_column(default='')
    direct: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class ChangeEvent(Base):
    __tablename__ = 'change_events'
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey('change_requests.id'), index=True)
    action: Mapped[str] = mapped_column(String(30))
    actor_id: Mapped[int]
    actor_name: Mapped[str] = mapped_column(String(100))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    note: Mapped[str] = mapped_column(default='')
    payload: Mapped[dict] = mapped_column(JSON)

class ChangeUpload(Base):
    __tablename__ = 'change_uploads'
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey('change_requests.id'), index=True)
    key: Mapped[str]
    original: Mapped[str]
    size: Mapped[int]
