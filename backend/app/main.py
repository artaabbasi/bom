import hashlib, secrets, time, os, threading, csv, io, json, logging
from datetime import datetime, timezone, date
from contextlib import contextmanager
from pathlib import Path
from decimal import Decimal
from typing import Literal
from fastapi import FastAPI, Depends, HTTPException, UploadFile, Form, Query, Request
from fastapi.responses import Response, FileResponse
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, text, or_, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer
from .db import Session
from .models import User, Token, Part, Category, BOMLine, Document, AuditEvent, ProductionReport
from .bom import calculate, excel
from .audit import request_context, metadata, set_actor, record, serialize
from .presentation import validate_day, dual_day, dual_stamp

app=FastAPI(title='مدیریت قطعات و BOM')
app.add_middleware(CORSMiddleware,allow_origins=list({os.getenv('FRONTEND_ORIGIN','http://localhost:5173'),'http://127.0.0.1:5173'}),allow_methods=['*'],allow_headers=['*'])
security=HTTPBearer(); lock=threading.RLock()

@app.middleware('http')
async def audit_request(request:Request, call_next):
    context=metadata(request)
    context.update(username='anonymous', role='')
    reset=request_context.set(context)
    def failed_request(status):
        try:
            with Session.begin() as session:
                record(session, 'login_failed' if request.url.path=='/auth/login' else 'denied' if status in (401,403) else 'failed',
                       'session' if request.url.path=='/auth/login' else 'request',
                       entity_label='تلاش ورود ناموفق' if request.url.path=='/auth/login' else request.url.path,
                       details={'status_code':status})
        except Exception:
            logging.getLogger(__name__).exception('Failed to persist unsuccessful request audit')
    try:
        try: response=await call_next(request)
        except Exception:
            await run_in_threadpool(failed_request,500)
            raise
        response.headers['X-Request-ID']=context['request_id']
        if response.status_code>=400 and request.method!='OPTIONS':
            await run_in_threadpool(failed_request,response.status_code)
        return response
    finally: request_context.reset(reset)
def fail(message): raise HTTPException(400,message)
def password_hash(password, salt=None):
    salt=salt or secrets.token_hex(16)
    return salt+':'+hashlib.scrypt(password.encode(),salt=salt.encode(),n=16384,r=8,p=1).hex()
def db():
    with Session() as s:
        try: yield s; s.commit()
        except IntegrityError: s.rollback(); raise HTTPException(409,'رکورد تکراری یا ارتباط وابسته وجود دارد')
def current(auth: HTTPAuthorizationCredentials=Depends(security),s=Depends(db)):
    t=s.get(Token,hashlib.sha256(auth.credentials.encode()).hexdigest())
    if not t or t.expires<time.time(): raise HTTPException(401,'لطفاً وارد شوید')
    user=s.get(User,t.user_id)
    set_actor(user)
    return user
def editor(u=Depends(current)):
    if u.role not in ('admin','editor'): raise HTTPException(403,'دسترسی ویرایش لازم است')
    return u
def admin(u=Depends(current)):
    if u.role!='admin': raise HTTPException(403,'دسترسی مدیر لازم است')
    return u
@contextmanager
def graph_lock(s):
    with lock:
        if s.bind.dialect.name=='postgresql': s.execute(text('SELECT pg_advisory_xact_lock(724198)'))
        elif s.bind.dialect.name=='sqlite' and not s.connection().connection.driver_connection.in_transaction:
            s.execute(text('BEGIN IMMEDIATE'))
        s.expire_all()
        yield
        s.commit()
def get(s,model,id):
    item=s.get(model,id)
    if not item: raise HTTPException(404,'یافت نشد')
    return item
class Login(BaseModel):
    username: str
    password: str
class UserInput(Login):
    password: str=Field(min_length=10)
    role: Literal['admin','editor','viewer']
class PartInput(BaseModel):
    code: str=Field(min_length=1,max_length=100)
    name: str=Field(min_length=1,max_length=300)
    description: str=''
    unit: str=Field(default='عدد',min_length=1)
    supply: Literal['BUY','MAKE']='BUY'
    active: bool=True
    category_id: int|None=None
class CategoryInput(BaseModel):
    name: str=Field(min_length=1)
    parent_id: int|None=None
class LineInput(BaseModel):
    component_part_id: int
    quantity: Decimal=Field(gt=0,max_digits=38,decimal_places=18)
    note: str=''
class ReportInput(BaseModel):
    part_id: int
    quantity: Decimal=Field(gt=0,allow_inf_nan=False)
    customer_name: str=Field(default='',max_length=200)
    order_number: str=Field(default='',max_length=100)
    due_date: date|None=None
    notes: str=Field(default='',max_length=2000)
    @field_validator('due_date')
    @classmethod
    def convertible_day(cls,value):return validate_day(value)
class DocInput(BaseModel):
    title: str=Field(min_length=1)
    kind: str=Field(min_length=1)
    drawing: str=''
    revision: str=''
@app.get('/health')
def health(s=Depends(db)):
    s.execute(text('SELECT 1')); return {'status':'ok'}
@app.post('/auth/login')
def login(data:Login,s=Depends(db)):
    u=s.scalar(select(User).where(User.username==data.username))
    if not u or not secrets.compare_digest(u.password,password_hash(data.password,u.password.split(':')[0])): raise HTTPException(401,'نام کاربری یا رمز نادرست است')
    set_actor(u)
    record(s,'login','session',u.id,u.username)
    token=secrets.token_urlsafe(32); s.add(Token(id=hashlib.sha256(token.encode()).hexdigest(),user_id=u.id,expires=time.time()+28800))
    s.commit()
    return dict(token=token,role=u.role,username=u.username)
@app.post('/auth/logout')
def logout(auth:HTTPAuthorizationCredentials=Depends(security),u=Depends(current),s=Depends(db)):
    token=s.get(Token,hashlib.sha256(auth.credentials.encode()).hexdigest())
    s.delete(token)
    record(s,'logout','session',u.id,u.username)
    s.commit()
    return {'ok':True}
@app.get('/users',dependencies=[Depends(admin)])
def users(s=Depends(db)): return [dict(id=u.id,username=u.username,role=u.role) for u in s.scalars(select(User))]
@app.post('/users',dependencies=[Depends(admin)])
def create_user(data:UserInput,s=Depends(db)):
    u=User(username=data.username,password=password_hash(data.password),role=data.role); s.add(u); s.commit(); return {'id':u.id}
@app.get('/parts',dependencies=[Depends(current)])
def parts(q:str='',category_id:int|None=None,supply:str|None=None,active:bool|None=None,page:int=1,size:int=Query(default=25,ge=1,le=100),s=Depends(db)):
    stmt=select(Part).where(or_(Part.code.ilike('%'+q+'%'),Part.name.ilike('%'+q+'%')))
    if category_id:
        cats=list(s.scalars(select(Category))); ids={category_id}
        while True:
            new=ids|{c.id for c in cats if c.parent_id in ids}
            if new==ids: break
            ids=new
        stmt=stmt.where(Part.category_id.in_(ids))
    if supply: stmt=stmt.where(Part.supply==supply)
    if active is not None: stmt=stmt.where(Part.active==active)
    return dict(items=list(s.scalars(stmt.order_by(Part.code).offset((max(page,1)-1)*size).limit(size))),total=s.scalar(select(func.count()).select_from(stmt.subquery())))
@app.post('/parts',dependencies=[Depends(admin)])
def create_part(data:PartInput,s=Depends(db)):
    with graph_lock(s):
        p=changes.validate_and_apply(s,'part',None,dict(fields=data.model_dump(),bom=[],documents=[]))
        changes.direct(s,'part',p.id,None)
    return p
@app.get('/parts/{id}',dependencies=[Depends(current)])
def part(id:int,s=Depends(db)): return get(s,Part,id)
@app.put('/parts/{id}',dependencies=[Depends(admin)])
def update_part(id:int,data:PartInput,s=Depends(db)):
    with graph_lock(s):
        before=changes.snapshot(s,'part',id); payload=changes.editable_payload(before); payload['fields']=data.model_dump()
        p=changes.validate_and_apply(s,'part',id,payload)
        changes.direct(s,'part',id,before)
    return p
@app.get('/categories',dependencies=[Depends(current)])
def categories(s=Depends(db)): return list(s.scalars(select(Category)))
@app.post('/categories',dependencies=[Depends(admin)])
def create_category(data:CategoryInput,s=Depends(db)):
    with graph_lock(s):
        c=changes.validate_and_apply(s,'category',None,dict(fields=data.model_dump()))
        changes.direct(s,'category',c.id,None)
    return c
@app.put('/categories/{id}',dependencies=[Depends(admin)])
def update_category(id:int,data:CategoryInput,s=Depends(db)):
    with graph_lock(s):
        before=changes.snapshot(s,'category',id)
        c=changes.validate_and_apply(s,'category',id,dict(fields=data.model_dump()))
        changes.direct(s,'category',id,before)
    return c
@app.delete('/categories/{id}',dependencies=[Depends(admin)])
def delete_category(id:int,s=Depends(db)):
    with graph_lock(s):
        if s.scalar(select(Category).where(Category.parent_id==id)) or s.scalar(select(Part).where(Part.category_id==id)): fail('دسته دارای فرزند یا قطعه است')
        s.delete(get(s,Category,id))
    return {'ok':True}
@app.get('/parts/{id}/bom',dependencies=[Depends(current)])
def bom(id:int,s=Depends(db)):
    get(s,Part,id)
    rows=s.execute(select(BOMLine,Part).join(Part,Part.id==BOMLine.component_part_id).where(BOMLine.parent_part_id==id).order_by(Part.code))
    return [dict(id=line.id,parent_part_id=line.parent_part_id,component_part_id=line.component_part_id,
                 quantity=str(line.quantity),note=line.note,
                 component=dict(id=component.id,code=component.code,name=component.name,unit=component.unit,
                                supply=component.supply,active=component.active)) for line,component in rows]
@app.get('/parts/{id}/where-used',dependencies=[Depends(current)])
def where_used(id:int,s=Depends(db)): return list(s.scalars(select(Part).join(BOMLine,BOMLine.parent_part_id==Part.id).where(BOMLine.component_part_id==id)))
@app.put('/parts/{id}/bom',dependencies=[Depends(admin)])
def save_line(id:int,data:LineInput,s=Depends(db)):
    with graph_lock(s):
        before=changes.snapshot(s,'part',id)
        p=get(s,Part,id); c=get(s,Part,data.component_part_id)
        if p.supply!='MAKE' or not p.active or not c.active: fail('والد باید ساختنی فعال و جزء باید فعال باشد')
        lines=list(s.scalars(select(BOMLine))); graph={}
        for l in lines: graph.setdefault(l.parent_part_id,[]).append(l.component_part_id)
        stack=[(c.id,[id,c.id])]
        while stack:
            n,path=stack.pop()
            if n==id: fail('چرخه: '+' → '.join(get(s,Part,x).code for x in path))
            stack.extend((v,path+[v]) for v in graph.get(n,[]) if v not in path or v==id)
        line=next((l for l in lines if l.parent_part_id==id and l.component_part_id==c.id),None)
        if line: line.quantity=data.quantity; line.note=data.note
        else: line=BOMLine(parent_part_id=id,**data.model_dump()); s.add(line)
        s.flush(); changes.direct(s,'part',id,before)
    return line
@app.delete('/bom/{id}',dependencies=[Depends(admin)])
def delete_line(id:int,s=Depends(db)):
    with graph_lock(s):
        line=get(s,BOMLine,id); pid=line.parent_part_id; before=changes.snapshot(s,'part',pid)
        s.delete(line); s.flush(); changes.direct(s,'part',pid,before)
    return {'ok':True}
def report(data,s):
    with graph_lock(s):
        try: return calculate({p.id:p for p in s.scalars(select(Part))},list(s.scalars(select(BOMLine))),data.part_id,data.quantity)
        except ValueError as e: fail(str(e))
@app.post('/reports/preview',dependencies=[Depends(current)])
def preview(data:ReportInput,s=Depends(db)):
    result=report(data,s)
    p=get(s,Part,data.part_id)
    record(s,'preview','report',p.id,f'{p.code} — {p.name}',part_ids=[p.id],details={'part_id':p.id,'quantity':str(data.quantity)})
    s.commit()
    return JSONResponse(jsonable_encoder(result,custom_encoder={Decimal:str}))
def save_production_report(data,u,s,action):
    result=report(data,s); root=result['rows'][0]
    saved=ProductionReport(actor_id=u.id,username=u.username,part_id=data.part_id,part_code=root['code'],part_name=root['name'],
                           quantity=str(data.quantity),customer_name=data.customer_name.strip(),order_number=data.order_number.strip(),
                           notes=data.notes.strip(),due_date=data.due_date,incomplete=result['incomplete'],result=jsonable_encoder(result,custom_encoder={Decimal:str}))
    s.add(saved);s.flush()
    saved.content=excel(result,dict(id=saved.id,customer_name=saved.customer_name,order_number=saved.order_number,
                        notes=saved.notes,due_date=saved.due_date.isoformat() if saved.due_date else '',part_code=root['code'],part_name=root['name'],quantity=str(data.quantity),username=u.username,
                        created_at=saved.created_at.replace(tzinfo=timezone.utc).isoformat()))
    record(s,action,'report',saved.id,f"{root['code']} — {root['name']}",part_ids=[data.part_id],
           after=dict(customer_name=saved.customer_name,order_number=saved.order_number,notes=saved.notes,quantity=saved.quantity,due_date=saved.due_date.isoformat() if saved.due_date else None),
           changed_fields=['customer_name','order_number','quantity','due_date','notes'],
           details={'part_id':data.part_id,'quantity':str(data.quantity),'report_id':saved.id,'customer_name':saved.customer_name,'order_number':saved.order_number})
    s.commit()
    return saved

@app.post('/reports',dependencies=[Depends(current)])
def create_production_report(data:ReportInput,u=Depends(current),s=Depends(db)):
    return report_summary(save_production_report(data,u,s,'create'))

@app.post('/reports/excel',dependencies=[Depends(current)])
def export(data:ReportInput,u=Depends(current),s=Depends(db)):
    saved=save_production_report(data,u,s,'export')
    return Response(saved.content,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'attachment; filename="production-report-{saved.id}.xlsx"'})

def report_summary(row):
    stamp=row.created_at
    return dict(id=row.id,created_at=(stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp).isoformat(),
                username=row.username,part_id=row.part_id,part_code=row.part_code,part_name=row.part_name,quantity=row.quantity,
                customer_name=row.customer_name,order_number=row.order_number,due_date=row.due_date.isoformat() if row.due_date else None,notes=row.notes,incomplete=row.incomplete)

@app.get('/reports/history')
def report_history(q:str='',page:int=Query(1,ge=1),size:int=Query(25,ge=1,le=100),u=Depends(current),s=Depends(db)):
    stmt=select(ProductionReport).options(defer(ProductionReport.content),defer(ProductionReport.result))
    if u.role!='admin':stmt=stmt.where(ProductionReport.actor_id==u.id)
    if q:
        pattern='%'+q+'%'
        stmt=stmt.where(or_(*(column.ilike(pattern) for column in (ProductionReport.part_code,ProductionReport.part_name,ProductionReport.customer_name,ProductionReport.order_number,ProductionReport.notes,ProductionReport.username))))
    total=s.scalar(select(func.count()).select_from(stmt.subquery()))
    return dict(items=[report_summary(row) for row in s.scalars(stmt.order_by(ProductionReport.id.desc()).offset((page-1)*size).limit(size))],total=total)

def accessible_report(id,u,s):
    row=get(s,ProductionReport,id)
    if u.role!='admin' and row.actor_id!=u.id:raise HTTPException(403,'دسترسی به گزارش کاربر دیگر ندارید')
    return row

@app.get('/reports/history/{id}')
def report_history_detail(id:int,u=Depends(current),s=Depends(db)):
    row=accessible_report(id,u,s)
    return dict(**report_summary(row),result=row.result)

@app.get('/reports/history/{id}/excel')
def report_history_excel(id:int,u=Depends(current),s=Depends(db)):
    row=accessible_report(id,u,s)
    record(s,'download','report',row.id,f'{row.part_code} — {row.part_name}',part_ids=[row.part_id],details={'part_id':row.part_id,'report_id':row.id,'order_number':row.order_number})
    s.commit()
    return Response(row.content,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'attachment; filename="production-report-{row.id}.xlsx"'})
class Storage:
    def __init__(self): self.root=Path(os.getenv('STORAGE_PATH','./storage')); self.root.mkdir(parents=True,exist_ok=True)
    def path(self,key): return self.root/key
storage=Storage()
@app.get('/parts/{id}/documents',dependencies=[Depends(current)])
def documents(id:int,s=Depends(db)): return list(s.scalars(select(Document).where(Document.part_id==id)))
@app.post('/parts/{id}/documents',dependencies=[Depends(admin)])
async def upload(id:int,file:UploadFile,title:str=Form(...),kind:str=Form(...),drawing:str=Form(''),revision:str=Form(''),s=Depends(db)):
    get(s,Part,id); original=Path((file.filename or 'file').replace('\\','/')).name
    if Path(original).suffix.lower() not in os.getenv('ALLOWED_EXTENSIONS','.pdf,.png,.jpg,.jpeg,.docx,.xlsx,.dwg,.dxf,.step,.stp,.iges,.igs').split(','): fail('پسوند مجاز نیست')
    key=secrets.token_hex(24); path=storage.path(key); size=0
    try:
        with path.open('wb') as out:
            while chunk:=await file.read(65536):
                size+=len(chunk)
                if size>int(os.getenv('MAX_UPLOAD_BYTES','20971520')): fail('حجم فایل بیش از حد مجاز است')
                out.write(chunk)
        with graph_lock(s):
            before=changes.snapshot(s,'part',id)
            d=Document(part_id=id,title=title,kind=kind,original=original,key=key,size=size,drawing=drawing,revision=revision); s.add(d); s.flush()
            changes.direct(s,'part',id,before)
        return d
    except BaseException:
        path.unlink(missing_ok=True); s.rollback(); raise
@app.get('/documents/{id}/download',dependencies=[Depends(current)])
def download(id:int,s=Depends(db)):
    d=get(s,Document,id)
    if not storage.path(d.key).is_file(): raise HTTPException(404,'فایل سند یافت نشد')
    record(s,'download','document',d.id,d.title,part_ids=[d.part_id],details={'part_id':d.part_id,'original':d.original})
    s.commit()
    return FileResponse(storage.path(d.key),filename=d.original,media_type='application/octet-stream')
@app.put('/documents/{id}',dependencies=[Depends(admin)])
def rename(id:int,data:DocInput,s=Depends(db)):
    with graph_lock(s):
        d=get(s,Document,id); before=changes.snapshot(s,'part',d.part_id)
        for k,v in data.model_dump().items(): setattr(d,k,v)
        s.flush(); changes.direct(s,'part',d.part_id,before)
    return d
@app.delete('/documents/{id}',dependencies=[Depends(admin)])
def delete_document(id:int,s=Depends(db)):
    with graph_lock(s):
        d=get(s,Document,id); key=d.key; pid=d.part_id; before=changes.snapshot(s,'part',pid)
        s.delete(d); s.flush(); changes.direct(s,'part',pid,before)
    storage.path(key).unlink(missing_ok=True); return {'ok':True}

def audit_filters(q:str='',entity_type:str='',action:str='',username:str='',ip:str='',
                  part_id:int|None=None,start:datetime|None=None,end:datetime|None=None):
    if start: start=start.replace(tzinfo=timezone.utc) if start.tzinfo is None else start.astimezone(timezone.utc)
    if end: end=end.replace(tzinfo=timezone.utc) if end.tzinfo is None else end.astimezone(timezone.utc)
    if start and end and start>end: fail('زمان شروع باید پیش از زمان پایان باشد')
    return dict(q=q,entity_type=entity_type,action=action,username=username,ip=ip,part_id=part_id,start=start,end=end)

def audit_statement(filters):
    stmt=select(AuditEvent)
    if filters['q']:
        pattern='%'+filters['q']+'%'
        stmt=stmt.where(or_(AuditEvent.entity_label.ilike(pattern),AuditEvent.username.ilike(pattern),AuditEvent.ip_address.ilike(pattern),AuditEvent.device_id.ilike(pattern),AuditEvent.request_id.ilike(pattern)))
    for key,column in [('entity_type',AuditEvent.entity_type),('action',AuditEvent.action),('username',AuditEvent.username),('ip',AuditEvent.ip_address)]:
        if filters[key]: stmt=stmt.where(column==filters[key])
    if filters['start']: stmt=stmt.where(AuditEvent.occurred_at>=filters['start'])
    if filters['end']: stmt=stmt.where(AuditEvent.occurred_at<=filters['end'])
    pid=filters['part_id']
    if pid is not None:
        conditions=[(AuditEvent.entity_type=='part') & (AuditEvent.entity_id==str(pid))]
        for field in ('parent_part_id','component_part_id','part_id'):
            conditions.extend([AuditEvent.before[field].as_integer()==pid,AuditEvent.after[field].as_integer()==pid])
        conditions.append(AuditEvent.entity_type.in_(['document','report']) & (AuditEvent.details['part_id'].as_integer()==pid))
        stmt=stmt.where(or_(*conditions))
    return stmt

@app.get('/audit',dependencies=[Depends(admin)])
def audit_events(filters:dict=Depends(audit_filters),page:int=Query(1,ge=1),size:int=Query(25,ge=1,le=100),s=Depends(db)):
    stmt=audit_statement(filters)
    total=s.scalar(select(func.count()).select_from(stmt.subquery()))
    rows=s.scalars(stmt.order_by(AuditEvent.id.desc()).offset((page-1)*size).limit(size))
    return dict(items=[serialize(row) for row in rows],total=total,page=page,size=size,
                actors=s.scalar(select(func.count(func.distinct(AuditEvent.username))).where(AuditEvent.id.in_(stmt.with_only_columns(AuditEvent.id)))),
                started_at=s.scalar(select(func.min(AuditEvent.occurred_at))))

@app.get('/audit/export',dependencies=[Depends(admin)])
def audit_export(filters:dict=Depends(audit_filters),s=Depends(db)):
    stmt=audit_statement(filters)
    count=s.scalar(select(func.count()).select_from(stmt.subquery()))
    if count>10000: fail('خروجی حداکثر ۱۰۰۰۰ رویداد است؛ بازه یا فیلترها را محدود کنید')
    stream=io.StringIO(); writer=csv.writer(stream)
    columns=['id','occurred_at','occurred_at_shamsi_gregorian_UTC','username','role','action','entity_type','entity_id','entity_label','ip_address','user_agent','device_id','request_id','changed_fields','before','after','details','source']
    writer.writerow(columns)
    for row in s.scalars(stmt.order_by(AuditEvent.id.desc())):
        data=serialize(row);data['occurred_at_shamsi_gregorian_UTC']=dual_stamp(row.occurred_at); values=[]
        for key in columns:
            value=json.dumps(data[key],ensure_ascii=False) if isinstance(data[key],(dict,list)) else str(data[key] if data[key] is not None else '')
            values.append("'"+value if value.lstrip().startswith(('=','+','-','@')) else value)
        writer.writerow(values)
    record(s,'export','audit',entity_label='خروجی تاریخچه فعالیت‌ها',details={'count':count})
    s.commit()
    return Response(stream.getvalue().encode('utf-8-sig'),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="audit-events.csv"'})

@app.get('/catalog',dependencies=[Depends(current)])
def catalog(s=Depends(db)):
    with graph_lock(s):
        categories=[dict(id=c.id,name=c.name,parent_id=c.parent_id) for c in s.scalars(select(Category).order_by(Category.name))]
        documents=dict(s.execute(select(Document.part_id,func.count()).group_by(Document.part_id)).all())
        parts=[dict(id=p.id,code=p.code,name=p.name,unit=p.unit,supply=p.supply,active=p.active,
                    category_id=p.category_id,description=p.description,document_count=documents.get(p.id,0)) for p in s.scalars(select(Part).order_by(Part.code))]
        lines=[dict(id=line.id,parent_part_id=line.parent_part_id,component_part_id=line.component_part_id,quantity=str(line.quantity),note=line.note) for line in s.scalars(select(BOMLine))]
    return dict(categories=categories,parts=parts,lines=lines)

class CatalogMove(BaseModel):
    entity_type: Literal['part','category']
    entity_id: int
    parent_id: int|None=None

@app.post('/catalog/move',dependencies=[Depends(admin)])
def move_catalog_item(data:CatalogMove,s=Depends(db)):
    if data.entity_type=='category':
        item=get(s,Category,data.entity_id)
        return update_category(item.id,CategoryInput(name=item.name,parent_id=data.parent_id),s)
    item=get(s,Part,data.entity_id)
    return update_part(item.id,PartInput(**{field:getattr(item,field) for field in PartInput.model_fields if field!='category_id'},category_id=data.parent_id),s)

# Register order routes after shared authentication and graph-lock dependencies exist.
from . import orders_api  # noqa: E402,F401

from . import changes  # noqa: E402,F401

from . import import_api  # noqa: E402,F401
