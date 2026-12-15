from datetime import datetime, timezone, date
from decimal import Decimal
from pydantic import BaseModel, Field, field_validator
from fastapi import Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from sqlalchemy import select, func, or_
from sqlalchemy.orm import defer
from .main import app, current, db, graph_lock, get
from .models import ProductionOrder, Part, BOMLine
from .orders import calculate_order, order_excel
from .audit import record
from .presentation import validate_day

class StageInput(BaseModel):
    part_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0,max_digits=38,decimal_places=18,allow_inf_nan=False)
    due_date: date
    label: str = Field(default='',max_length=100)
    @field_validator('due_date')
    @classmethod
    def convertible_day(cls,value):return validate_day(value)

class OrderInput(BaseModel):
    order_number: str = Field(min_length=1,max_length=100)
    title: str = Field(min_length=1,max_length=200)
    customer_name: str = Field(default='',max_length=200)
    notes: str = Field(default='',max_length=2000)
    stages: list[StageInput] = Field(min_length=1,max_length=100)
    @field_validator('order_number','title')
    @classmethod
    def required_text(cls,value):
        if not value.strip():raise ValueError('مقدار خالی مجاز نیست')
        return value.strip()

class OrderUpdate(OrderInput):
    version: int = Field(ge=1)

def encoded(value):return jsonable_encoder(value,custom_encoder={Decimal:str})
def snapshot(data,s):
    try:return calculate_order({p.id:p for p in s.scalars(select(Part))},list(s.scalars(select(BOMLine).order_by(BOMLine.id))),[x.model_dump() for x in data.stages])
    except ValueError as e:raise HTTPException(400,str(e))

def summary(row):
    def stamp(value):return value.replace(tzinfo=timezone.utc).isoformat() if value.tzinfo is None else value.isoformat()
    dates=[stage['due_date'] for stage in row.stages]
    return dict(id=row.id,order_number=row.order_number,title=row.title,customer_name=row.customer_name,notes=row.notes,
                version=row.version,username=row.username,created_at=stamp(row.created_at),updated_at=stamp(row.updated_at),
                stage_count=len(row.stages),first_due_date=min(dates),last_due_date=max(dates),incomplete=row.result['incomplete'])

def accessible(id,u,s):
    row=get(s,ProductionOrder,id)
    if u.role!='admin' and row.actor_id!=u.id:raise HTTPException(403,'دسترسی به سفارش کاربر دیگر ندارید')
    return row

@app.post('/orders/preview')
def preview_order(data:OrderInput,u=Depends(current),s=Depends(db)):
    with graph_lock(s):result=snapshot(data,s)
    return encoded(result)

def save(data,u,s,id=None):
    with graph_lock(s):
        row=accessible(id,u,s) if id else ProductionOrder(actor_id=u.id,username=u.username)
        if id and row.version!=data.version:raise HTTPException(409,'سفارش تغییر کرده است؛ نسخه جدید را دوباره باز کنید')
        before={key:getattr(row,key) for key in ('version','stages','order_number','title','customer_name','notes')} if id else None
        result=snapshot(data,s)
        for key in ('order_number','title','customer_name','notes'):setattr(row,key,getattr(data,key).strip())
        row.stages=encoded([stage.model_dump() for stage in data.stages]);row.result=encoded(result)
        row.version=row.version+1 if id else 1;row.updated_at=datetime.now(timezone.utc)
        if not id:s.add(row)
        s.flush()
        row.content=order_excel(result,summary(row))
        record(s,'update' if id else 'create','order',row.id,row.order_number, before=before,
               after={key:getattr(row,key) for key in ('version','stages','order_number','title','customer_name','notes')},
               part_ids=sorted({x.part_id for x in data.stages}),changed_fields=['stages','order_number','title','customer_name','notes'],
               details={'order_id':row.id,'version':row.version,'stage_count':len(data.stages)})
    return dict(**summary(row),stages=row.stages,result=row.result)

@app.post('/orders')
def create_order(data:OrderInput,u=Depends(current),s=Depends(db)):return save(data,u,s)

@app.put('/orders/{id}')
def update_order(id:int,data:OrderUpdate,u=Depends(current),s=Depends(db)):return save(data,u,s,id)

@app.get('/orders')
def list_orders(q:str='',page:int=Query(1,ge=1),size:int=Query(25,ge=1,le=100),u=Depends(current),s=Depends(db)):
    stmt=select(ProductionOrder).options(defer(ProductionOrder.content))
    if u.role!='admin':stmt=stmt.where(ProductionOrder.actor_id==u.id)
    if q:stmt=stmt.where(or_(*(col.ilike('%'+q+'%') for col in (ProductionOrder.order_number,ProductionOrder.title,ProductionOrder.customer_name))))
    total=s.scalar(select(func.count()).select_from(stmt.subquery()))
    return dict(total=total,items=[summary(row) for row in s.scalars(stmt.order_by(ProductionOrder.updated_at.desc(),ProductionOrder.id.desc()).offset((page-1)*size).limit(size))])

@app.get('/orders/{id}')
def order_detail(id:int,u=Depends(current),s=Depends(db)):
    row=accessible(id,u,s);return dict(**summary(row),stages=row.stages,result=row.result)

@app.get('/orders/{id}/excel')
def download_order(id:int,u=Depends(current),s=Depends(db)):
    row=accessible(id,u,s)
    record(s,'download','order',row.id,row.order_number,part_ids=sorted({x['part_id'] for x in row.stages}),details={'version':row.version})
    s.commit()
    return Response(row.content,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'attachment; filename="production-order-{id}-v{row.version}.xlsx"'})
