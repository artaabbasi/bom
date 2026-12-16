"""Catalog drafts are isolated JSON snapshots; approval and audit share one transaction."""
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import secrets, os
from typing import Literal
from fastapi import Depends, HTTPException, UploadFile, Form, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError, ConfigDict
from sqlalchemy import select, or_
from .models import ChangeRequest, ChangeEvent, ChangeUpload, Part, Category, BOMLine, Document, AuditEvent
from .audit import record, request_context
from .main import app, db, current, editor, admin, graph_lock, get, fail, PartInput, CategoryInput, LineInput, DocInput

def now(): return datetime.now(timezone.utc)
def conflict(message): raise HTTPException(409, message)

def snapshot(s, kind, id):
    row=get(s, Part if kind=='part' else Category, id)
    fields={k:getattr(row,k) for k in (PartInput if kind=='part' else CategoryInput).model_fields}
    result={'fields':fields}
    if kind=='part':
        result['bom']=[dict(component_part_id=l.component_part_id, quantity=str(l.quantity), note=l.note)
                       for l in s.scalars(select(BOMLine).where(BOMLine.parent_part_id==id).order_by(BOMLine.component_part_id))]
        result['documents']=[dict(id=d.id,title=d.title,kind=d.kind,drawing=d.drawing,revision=d.revision,
                                  original=d.original,size=d.size)
                             for d in s.scalars(select(Document).where(Document.part_id==id).order_by(Document.id))]
    # Include the latest related audit revision: even edit-and-revert is a conflict.
    result['revision']=max((a.id for a in s.scalars(select(AuditEvent).where(AuditEvent.entity_type.in_([kind,'bom','document'])))
                            if (a.entity_type==kind and a.entity_id==str(id)) or (kind=='part' and id in a.part_ids)),default=0)
    return result

def editable_payload(snap):
    if snap is None: return {}
    result={k:v for k,v in snap.items() if k!='revision'}
    if 'documents' in result:
        result['documents']=[{k:v for k,v in d.items() if k not in ('original','size')} for d in result['documents']]
    return result

class Payload(BaseModel):
    model_config=ConfigDict(extra='forbid')
    fields: dict
    category_request_id: int|None=None
    bom: list[dict]=Field(default_factory=list, max_length=1000)
    documents: list[dict]=Field(default_factory=list, max_length=500)

def normalize(kind, raw):
    try:
        data=Payload.model_validate(raw)
        schema=PartInput if kind=='part' else CategoryInput
        if set(data.fields)-set(schema.model_fields): fail('فیلد ناشناخته')
        fields=schema.model_validate(data.fields).model_dump(mode='json')
        if not fields['name'].strip() or (kind=='part' and not fields['code'].strip()):fail('نام و کد نباید خالی باشند')
        if kind=='category':
            if data.bom or data.documents:fail('روابط قطعه برای دسته مجاز نیست')
            return {'fields':fields, **({'category_request_id':data.category_request_id} if data.category_request_id else {})}
        bom=[]; seen=set()
        for line in data.bom:
            if set(line)-set(LineInput.model_fields):fail('فیلد ناشناخته در BOM')
            item=LineInput.model_validate(line).model_dump(mode='json')
            if item['component_part_id'] in seen:fail('جزء تکراری در BOM')
            seen.add(item['component_part_id']); bom.append(item)
        docs=[]; seen=set()
        for doc in data.documents:
            if set(doc)-set(DocInput.model_fields)-{'id','upload_id'}:fail('فیلد ناشناخته در سند')
            item=DocInput.model_validate(doc).model_dump()
            key='id' if doc.get('id') else 'upload_id'
            value=int(doc.get(key) or 0)
            if value<=0 or (key,value) in seen:fail('شناسه سند نامعتبر یا تکراری است')
            seen.add((key,value)); docs.append({**item,key:value})
        return dict(fields=fields,bom=sorted(bom,key=lambda x:x['component_part_id']),documents=docs, **({'category_request_id':data.category_request_id} if data.category_request_id else {}))
    except (ValidationError,ValueError,TypeError) as e:
        raise HTTPException(422,'اطلاعات پیش‌نویس معتبر نیست: '+str(e))

def validate_and_apply(s, kind, entity_id, payload, request_id=None):
    fields=dict(payload['fields'])
    if payload.get('category_request_id'):
        dependency=get(s,ChangeRequest,payload['category_request_id'])
        if dependency.entity_type!='category' or dependency.status!='approved':conflict('ابتدا پیش‌نویس دسته والد را تأیید کنید')
        fields['parent_id' if kind=='category' else 'category_id']=dependency.entity_id
    if kind=='category':
        parent=fields['parent_id']; visited=set()
        while parent is not None:
            if parent==entity_id or parent in visited:fail('چرخه دسته‌بندی مجاز نیست')
            visited.add(parent); parent=get(s,Category,parent).parent_id
        item=get(s,Category,entity_id) if entity_id else Category()
        for k,v in fields.items():setattr(item,k,v)
        s.add(item); s.flush(); return item
    p=get(s,Part,entity_id) if entity_id else Part()
    if fields['category_id'] is not None:get(s,Category,fields['category_id'])
    duplicate=s.scalar(select(Part).where(Part.code==fields['code']))
    if duplicate and duplicate.id!=entity_id:conflict('کد قطعه قبلاً ثبت شده است')
    all_lines=list(s.scalars(select(BOMLine)))
    related=[l for l in all_lines if entity_id and entity_id in (l.parent_part_id,l.component_part_id)]
    if entity_id and fields['unit']!=p.unit and related:fail('تغییر واحد نیازمند مهاجرت مقادیر است')
    incoming=[l for l in all_lines if l.component_part_id==entity_id and get(s,Part,l.parent_part_id).active]
    if not fields['active'] and incoming:fail('قطعه در BOM فعال استفاده شده است')
    wanted=payload['bom']
    if wanted and (fields['supply']!='MAKE' or not fields['active']):fail('والد باید ساختنی فعال باشد')
    for k,v in fields.items():setattr(p,k,v)
    s.add(p); s.flush()
    graph={}
    for l in all_lines:
        if l.parent_part_id!=p.id:graph.setdefault(l.parent_part_id,[]).append(l.component_part_id)
    for l in wanted:
        c=get(s,Part,l['component_part_id'])
        if not c.active:fail('جزء باید فعال باشد')
        graph.setdefault(p.id,[]).append(c.id)
    visiting=set(); done=set()
    def visit(node):
        if node in visiting:fail('چرخه BOM مجاز نیست')
        if node in done:return
        visiting.add(node)
        for child in graph.get(node,[]):visit(child)
        visiting.remove(node);done.add(node)
    for node in graph:visit(node)
    existing={l.component_part_id:l for l in all_lines if l.parent_part_id==p.id}
    for l in wanted:
        line=existing.pop(l['component_part_id'],None)
        if line is None:line=BOMLine(parent_part_id=p.id);s.add(line)
        for k,v in l.items():setattr(line,k,Decimal(v) if k=='quantity' else v)
    for line in existing.values():s.delete(line)
    old_docs={d.id:d for d in s.scalars(select(Document).where(Document.part_id==p.id))}
    included=set()
    for doc in payload['documents']:
        if doc.get('id'):
            d=old_docs.get(doc['id'])
            if not d:fail('سند متعلق به این قطعه نیست')
            included.add(d.id)
        else:
            upload=get(s,ChangeUpload,doc['upload_id'])
            if not request_id or upload.request_id!=request_id:fail('فایل متعلق به این درخواست نیست')
            d=Document(part_id=p.id,key=upload.key,original=upload.original,size=upload.size);s.add(d)
        for k in DocInput.model_fields:setattr(d,k,doc[k])
    if set(old_docs)-included:fail('حذف سند در این گردش مجاز نیست')
    s.flush();return p

def event(s,row,u,action,note=''):
    s.add(ChangeEvent(request_id=row.id,action=action,actor_id=u.id,actor_name=u.username,note=note,payload=row.payload))
    record(s,action,'change_request',row.id,row.payload['fields'].get('name',''),details={'status':row.status,'entity_type':row.entity_type,'entity_id':row.entity_id})

def direct(s, kind, id, before):
    context=request_context.get() or {}
    if context.get('role')!='admin':return
    s.flush()
    after=snapshot(s,kind,id)
    if before==after:return
    row=ChangeRequest(entity_type=kind,entity_id=id,owner_id=context['actor_id'],owner_name=context['username'],
                      status='approved',before=before,payload=editable_payload(after),after=after,direct=True,
                      reviewer_id=context['actor_id'],reviewer_name=context['username'],decided_at=now())
    s.add(row);s.flush()
    from types import SimpleNamespace
    event(s,row,SimpleNamespace(id=context['actor_id'],username=context['username']),'direct','ثبت مستقیم مدیر')

class Start(BaseModel):
    entity_type: Literal['part','category']
    entity_id: int|None=None
    payload: dict|None=None
    note: str=Field(default='',max_length=4000)
class Save(BaseModel):
    version: int
    payload: dict
    note: str=Field(default='',max_length=4000)
class Decision(BaseModel):
    version: int
    note: str=Field(default='',max_length=4000)

def accessible(s,id,u,editable=False):
    row=get(s,ChangeRequest,id)
    if u.role!='admin' and row.owner_id!=u.id:raise HTTPException(403,'درخواست متعلق به شما نیست')
    if editable and (row.owner_id!=u.id or row.status!='draft'):conflict('فقط پیش‌نویس متعلق به خودتان قابل ویرایش است')
    return row
def check_version(row,version):
    if row.version!=version:conflict('درخواست تغییر کرده است؛ دوباره باز کنید')
def public(row):
    def encoded(value):
        if isinstance(value,datetime):return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value).isoformat()
        return value
    return {col.name:encoded(getattr(row,col.name)) for col in ChangeRequest.__table__.columns}

@app.get('/changes',dependencies=[Depends(editor)])
def listing(status:str='',page:int=Query(1,ge=1),u=Depends(current),s=Depends(db)):
    stmt=select(ChangeRequest)
    if u.role!='admin':stmt=stmt.where(ChangeRequest.owner_id==u.id)
    if status:stmt=stmt.where(ChangeRequest.status==status)
    return [public(r) for r in s.scalars(stmt.order_by(ChangeRequest.id.desc()).offset((page-1)*50).limit(50))]

@app.post('/changes')
def start(data:Start,u=Depends(editor),s=Depends(db)):
    with graph_lock(s):
        before=snapshot(s,data.entity_type,data.entity_id) if data.entity_id else None
        raw=data.payload if data.payload is not None else editable_payload(before)
        if not raw:raw={'fields':{'name':'دسته جدید'} if data.entity_type=='category' else {'code':'NEW','name':'قطعه جدید'}}
        row=ChangeRequest(entity_type=data.entity_type,entity_id=data.entity_id,owner_id=u.id,owner_name=u.username,
                          before=before,payload=normalize(data.entity_type,raw),note=data.note)
        s.add(row);s.flush();event(s,row,u,'draft_created')
    return public(row)

@app.get('/changes/{id}')
def detail(id:int,u=Depends(editor),s=Depends(db)):
    row=accessible(s,id,u)
    result=public(row)
    result['events']=[{c.name:((getattr(e,c.name).replace(tzinfo=timezone.utc) if getattr(e,c.name).tzinfo is None else getattr(e,c.name)).isoformat() if c.name=='occurred_at' else getattr(e,c.name)) for c in ChangeEvent.__table__.columns} for e in s.scalars(select(ChangeEvent).where(ChangeEvent.request_id==id).order_by(ChangeEvent.id))]
    return result

@app.put('/changes/{id}')
def save(id:int,data:Save,u=Depends(editor),s=Depends(db)):
    with graph_lock(s):
        s.expire_all();row=accessible(s,id,u,True);check_version(row,data.version)
        row.payload=normalize(row.entity_type,data.payload);row.note=data.note;row.version+=1;row.updated_at=now()
        event(s,row,u,'draft_saved')
    return public(row)

@app.post('/changes/{id}/submit')
def submit(id:int,data:Decision,u=Depends(editor),s=Depends(db)):
    with graph_lock(s):
        s.expire_all();row=accessible(s,id,u,True);check_version(row,data.version)
        row.payload=normalize(row.entity_type,row.payload)
        row.status='submitted';row.submitted_at=now();row.updated_at=now();row.version+=1
        event(s,row,u,'submitted',data.note)
    return public(row)

def decide(id:int,decision:Literal['approve','reject'],data:Decision,u=Depends(admin),s=Depends(db)):
    with graph_lock(s):
        s.expire_all();row=accessible(s,id,u);check_version(row,data.version)
        if row.status!='submitted':conflict('این درخواست در انتظار بررسی نیست')
        if decision=='reject' and not data.note.strip():fail('توضیح رد درخواست الزامی است')
        if decision=='approve':
            try:current_state=snapshot(s,row.entity_type,row.entity_id) if row.entity_id else None
            except HTTPException as e:
                if e.status_code==404:conflict('رکورد اصلی حذف شده است؛ درخواست جدید بسازید')
                raise
            if current_state!=row.before:conflict('داده اصلی پس از شروع پیش‌نویس تغییر کرده است؛ درخواست جدید با مبنای تازه بسازید')
            item=validate_and_apply(s,row.entity_type,row.entity_id,normalize(row.entity_type,row.payload),row.id)
            row.entity_id=item.id;row.after=snapshot(s,row.entity_type,item.id)
        row.status='approved' if decision=='approve' else 'rejected'
        row.reviewer_id=u.id;row.reviewer_name=u.username;row.review_note=data.note;row.decided_at=now();row.updated_at=now();row.version+=1
        event(s,row,u,row.status,data.note)
    return public(row)

@app.post('/changes/{id}/approve')
def approve(id:int,data:Decision,u=Depends(admin),s=Depends(db)):
    return decide(id,'approve',data,u,s)

@app.post('/changes/{id}/reject')
def reject(id:int,data:Decision,u=Depends(admin),s=Depends(db)):
    return decide(id,'reject',data,u,s)

@app.post('/changes/{id}/files')
async def upload(id:int,file:UploadFile,version:int=Form(...),u=Depends(editor),s=Depends(db)):
    from .main import storage
    # File is staged outside the live documents table; only approval publishes it.
    original=Path((file.filename or 'file').replace('\\','/')).name
    if Path(original).suffix.lower() not in os.getenv('ALLOWED_EXTENSIONS','.pdf,.png,.jpg,.jpeg,.docx,.xlsx,.dwg,.dxf,.step,.stp,.iges,.igs').split(','):fail('پسوند مجاز نیست')
    key=secrets.token_hex(24);path=storage.path(key);size=0
    try:
        with path.open('wb') as out:
            while chunk:=await file.read(65536):
                size+=len(chunk)
                if size>int(os.getenv('MAX_UPLOAD_BYTES','20971520')):fail('حجم فایل بیش از حد مجاز است')
                out.write(chunk)
        with graph_lock(s):
            s.expire_all();row=accessible(s,id,u,True);check_version(row,version)
            uploaded=ChangeUpload(request_id=id,key=key,original=original,size=size);s.add(uploaded);s.flush()
            row.payload={**row.payload,'documents':[*row.payload.get('documents',[]),dict(upload_id=uploaded.id,title=original,kind='سند',drawing='',revision='')]}
            row.version+=1;row.updated_at=now();event(s,row,u,'file_staged',original)
        return public(row)
    except BaseException:
        s.rollback();path.unlink(missing_ok=True);raise

@app.get('/changes/{id}/files/{upload_id}')
def staged_file(id:int,upload_id:int,u=Depends(editor),s=Depends(db)):
    from .main import storage
    accessible(s,id,u);upload=get(s,ChangeUpload,upload_id)
    if upload.request_id!=id:raise HTTPException(404,'یافت نشد')
    return FileResponse(storage.path(upload.key),filename=upload.original,media_type='application/octet-stream')
