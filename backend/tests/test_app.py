import os
os.environ['DATABASE_URL']='sqlite://'
os.environ['STORAGE_PATH']='./test-storage'
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace as O
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient
from app.main import app, db, password_hash
from app.db import Base
from app.models import User
from sqlalchemy.orm import Session, sessionmaker
from app.bom import calculate, excel

def test_report():
    parts={i:O(id=i,code=c,name=c,unit='عدد',supply='BUY' if i==4 else 'MAKE') for i,c in enumerate(['X','A','B','SCREW'],1)}
    lines=[O(parent_part_id=p,component_part_id=c,quantity=Decimal(q)) for p,c,q in [(1,2,'2'),(1,3,'1'),(2,4,'3'),(3,4,'2')]]
    r=calculate(parts,lines,1,Decimal(10))
    assert {x['code']:x['total'] for x in r['totals']}=={'A':20,'B':10,'SCREW':80}
    assert [x['need'] for x in r['rows'] if x['code']=='SCREW']==[60,20]
    wb=load_workbook(BytesIO(excel(r))); assert wb.sheetnames==['ساختار BOM','جمع نیاز']; assert wb.worksheets[1]['E4'].value==10
    assert wb.worksheets[0]['F5'].value==60
    assert wb.worksheets[1]['E3'].data_type=='n'
    parts[4].name='=1+1'
    escaped=load_workbook(BytesIO(excel(calculate(parts,lines,1,Decimal(10)))))
    assert escaped.worksheets[1]['B3'].data_type!='f'
    lines[0].quantity=Decimal('.25'); assert calculate(parts,lines,1,Decimal(10))['totals'][0]['total']==Decimal('2.50')
    assert calculate(parts,[],1,Decimal(1))['missing']==['X']
    deep={i:O(id=i,code=str(i),name='',unit='',supply='MAKE' if i<1100 else 'BUY') for i in range(1,1101)}
    assert len(calculate(deep,[O(parent_part_id=i,component_part_id=i+1,quantity=Decimal(1)) for i in range(1,1100)],1,Decimal(1))['rows'])==1100

def test_api_smoke(monkeypatch):
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool); Base.metadata.create_all(engine)
    monkeypatch.setattr('app.main.Session',sessionmaker(engine,expire_on_commit=False))
    def override():
        with Session(engine,expire_on_commit=False) as s:
            yield s
            s.commit()
    app.dependency_overrides[db]=override
    with Session(engine) as s:
        s.add_all([User(username='admin',password=password_hash('long-password'),role='admin'),User(username='viewer',password=password_hash('long-password'),role='viewer')]);s.commit()
    c=TestClient(app)
    def login(name): return {'Authorization':'Bearer '+c.post('/auth/login',json={'username':name,'password':'long-password'}).json()['token']}
    a=login('admin');v=login('viewer')
    def part(code):
        r=c.post('/parts',headers=a,json={'code':code,'name':code,'supply':'MAKE'});assert r.status_code==200,r.text;return r.json()['id']
    x=part('X');y=part('Y')
    assert c.get('/parts',headers=a).status_code==200
    assert c.put(f'/parts/{x}/bom',headers=a,json={'component_part_id':y,'quantity':'2.5'}).status_code==200
    assert c.put(f'/parts/{y}/bom',headers=a,json={'component_part_id':x,'quantity':1}).status_code==400
    assert c.put(f'/parts/{x}/bom',headers=a,json={'component_part_id':x,'quantity':1}).status_code==400
    assert c.put(f'/parts/{x}/bom',headers=a,json={'component_part_id':y,'quantity':'3'}).status_code==200
    bom=c.get(f'/parts/{x}/bom',headers=a).json()
    assert len(bom)==1
    assert bom[0]['component']==dict(id=y,code='Y',name='Y',unit='عدد',supply='MAKE',active=True)
    assert Decimal(bom[0]['quantity'])==3
    z=part('Z')
    assert c.put(f'/parts/{y}/bom',headers=a,json={'component_part_id':z,'quantity':1}).status_code==200
    assert c.put(f'/parts/{z}/bom',headers=a,json={'component_part_id':x,'quantity':1}).status_code==400
    assert c.put(f'/parts/{x}',headers=a,json={'code':'X','name':'X','supply':'BUY'}).status_code==400
    assert c.put(f'/parts/{y}',headers=a,json={'code':'Y','name':'Y','supply':'MAKE','active':False}).status_code==400
    assert c.put(f'/parts/{y}',headers=a,json={'code':'Y','name':'Y','supply':'MAKE','unit':'متر'}).status_code==400
    r=c.post('/reports/preview',headers=v,json={'part_id':x,'quantity':10});assert r.json()['incomplete']
    assert {row['code']:Decimal(row['total']) for row in r.json()['totals']}=={'Y':Decimal(30),'Z':Decimal(30)}
    precise=c.post('/reports/preview',headers=v,json={'part_id':x,'quantity':'0.000000000000000001'}).json()
    assert all(isinstance(row['total'],str) and Decimal(row['total'])==Decimal('0.000000000000000003') for row in precise['totals'])
    assert c.post('/reports/excel',headers=v,json={'part_id':x,'quantity':10}).status_code==200
    assert c.post('/parts',headers=v,json={'code':'bad','name':'bad'}).status_code==403
    cat=c.post('/categories',headers=a,json={'name':'root'}).json()['id']
    assert c.put(f'/categories/{cat}',headers=a,json={'name':'root','parent_id':cat}).status_code==400
    child=c.post('/categories',headers=a,json={'name':'child','parent_id':cat}).json()['id']
    assert c.put(f'/categories/{cat}',headers=a,json={'name':'root','parent_id':child}).status_code==400
    assert c.delete(f'/categories/{cat}',headers=a).status_code==400
    r=c.post(f'/parts/{x}/documents',headers=a,data={'title':'drawing','kind':'نقشه'},files={'file':('drawing.pdf',b'%PDF-test','application/pdf')});assert r.status_code==200,r.text
    doc=r.json()['id'];assert c.get(f'/documents/{doc}/download').status_code==401
    assert c.get(f'/documents/{doc}/download',headers=v).content==b'%PDF-test'
    assert c.delete(f'/documents/{doc}',headers=v).status_code==403
    assert c.delete(f'/documents/{doc}',headers=a).status_code==200
    app.dependency_overrides.clear()
