"""Transactional, append-only auditing. No credentials or file storage keys are captured."""
from contextvars import ContextVar
from datetime import datetime, timezone
from decimal import Decimal
from ipaddress import ip_address, ip_network
import os
import re
from uuid import uuid4
from sqlalchemy import event, inspect, select
from sqlalchemy.orm import Session as ORMSession
from .models import AuditEvent, Part, Category, BOMLine, Document, User

request_context = ContextVar('audit_request', default=None)
FIELDS = {
    Part: ('id', 'code', 'name', 'description', 'unit', 'supply', 'active', 'category_id'),
    Category: ('id', 'name', 'parent_id'),
    BOMLine: ('id', 'parent_part_id', 'component_part_id', 'quantity', 'note'),
    Document: ('id', 'part_id', 'title', 'kind', 'original', 'size', 'drawing', 'revision'),
    User: ('id', 'username', 'role'),
}
TYPES = {Part: 'part', Category: 'category', BOMLine: 'bom', Document: 'document', User: 'user'}

def metadata(request):
    peer = request.client.host if request.client else ''
    trusted = [ip_network(v.strip()) for v in os.getenv('TRUSTED_PROXY_IPS', '').split(',') if v.strip()]
    def is_trusted(value):
        try: return any(ip_address(value) in network for network in trusted)
        except ValueError: return False
    client_ip = peer
    if is_trusted(peer):
        try:
            chain = [str(ip_address(v.strip())) for v in request.headers.get('x-forwarded-for', '').split(',') if v.strip()] + [peer]
            for value in reversed(chain):
                client_ip = value
                if not is_trusted(value): break
        except ValueError: client_ip = peer
    device = request.headers.get('x-device-id', '')
    return dict(ip_address=client_ip[:64], user_agent=request.headers.get('user-agent', '')[:2048],
                device_id=device if re.fullmatch(r'[A-Za-z0-9_-]{1,100}', device) else '',
                request_id=str(uuid4()), method=request.method, path=request.url.path[:500], source='api')

def set_actor(user):
    context = request_context.get()
    if context is not None:
        context.update(actor_id=user.id, username=user.username, role=user.role)

def record(session, action, entity_type, entity_id='', entity_label='', before=None, after=None,
           changed_fields=None, part_ids=None, details=None):
    context = dict(request_context.get() or {})
    session.add(AuditEvent(action=action, entity_type=entity_type, entity_id=str(entity_id),
                           entity_label=entity_label[:500], before=before, after=after,
                           changed_fields=changed_fields or [], part_ids=part_ids or [], details=details or {},
                           actor_id=context.get('actor_id'), username=context.get('username', 'system'),
                           role=context.get('role', ''), **{k: context.get(k, '') for k in
                           ('ip_address', 'user_agent', 'device_id', 'request_id', 'method', 'path')},
                           source=context.get('source', 'system')))

def safe(value):
    if isinstance(value, Decimal): return str(value)
    if isinstance(value, datetime): return value.isoformat()
    return value

def snapshot(model, values):
    return {field: safe(values.get(field)) for field in FIELDS[model]}

def enrich(session, model, data):
    if data is None: return None
    result=dict(data)
    refs={'category_id':Category,'parent_id':Category} if model in (Part,Category) else {'parent_part_id':Part,'component_part_id':Part,'part_id':Part}
    for field,target in refs.items():
        value=data.get(field)
        if value is None: continue
        row=session.connection().execute(select(target.__table__).where(target.id==value)).mappings().first()
        if row:
            result[field.removesuffix('_id')+'_label']=f"{row['code']} — {row['name']}" if target is Part else row['name']
    return result

def related_parts(model, before, after):
    result = set()
    for data in (before, after):
        if not data: continue
        keys = ('id',) if model is Part else ('parent_part_id', 'component_part_id') if model is BOMLine else ('part_id',) if model is Document else ()
        result.update(data[k] for k in keys if data.get(k) is not None)
    return sorted(result)

def label(session, model, values):
    def part(pid):
        p = session.get(Part, pid)
        return f'{p.code} — {p.name}' if p else f'قطعه {pid}'
    if model is Part: return f"{values['code']} — {values['name']}"
    if model is Category: return values['name']
    if model is User: return values['username']
    if model is Document: return f"{values['title']} · {part(values['part_id'])}"
    return f"{part(values['parent_part_id'])} ← {part(values['component_part_id'])}"

@event.listens_for(ORMSession, 'before_flush')
def capture_changes(session, flush_context, instances):
    if any(isinstance(obj, AuditEvent) for obj in session.dirty | session.deleted):
        raise ValueError('Audit events are append-only')
    pending = session.info.setdefault('_audit_pending', [])
    for obj in session.new | session.dirty | session.deleted:
        model = type(obj)
        if model not in FIELDS: continue
        action = 'create' if obj in session.new else 'delete' if obj in session.deleted else 'update'
        if action == 'update' and not session.is_modified(obj, include_collections=False): continue
        before = None
        if action != 'create':
            stored = session.connection().execute(select(model.__table__).where(model.id == obj.id)).mappings().one()
            before = enrich(session, model, snapshot(model, stored))
        password_changed = model is User and inspect(obj).attrs.password.history.has_changes()
        pending.append((obj, model, action, before, password_changed))

@event.listens_for(ORMSession, 'after_flush_postexec')
def persist_changes(session, flush_context):
    pending = session.info.pop('_audit_pending', [])
    for obj, model, action, before, password_changed in pending:
        after = None if action == 'delete' else snapshot(model, {field: getattr(obj, field) for field in FIELDS[model]})
        changes = [field for field in FIELDS[model] if (before or {}).get(field) != (after or {}).get(field)]
        if password_changed: changes.append('password')
        if action == 'update' and not changes: continue
        values = after or before
        record(session, action, TYPES[model], values['id'], label(session, model, values), before, enrich(session, model, after), changes,
               related_parts(model, before, after))

@event.listens_for(ORMSession, 'after_rollback')
def discard_pending(session):
    session.info.pop('_audit_pending', None)

def serialize(row):
    result = {column.name: getattr(row, column.name) for column in AuditEvent.__table__.columns}
    stamp = row.occurred_at
    result['occurred_at'] = stamp.replace(tzinfo=timezone.utc).isoformat() if stamp.tzinfo is None else stamp.isoformat()
    return result
