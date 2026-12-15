import csv
import importlib.util
import io
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update, delete, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.db import Base
from app.main import app, db, password_hash, Storage
from app.models import AuditEvent, User, Part
from app.audit import request_context

@pytest.fixture
def client(monkeypatch, tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'audit-test.db'),connect_args={'check_same_thread':False})
    @event.listens_for(engine,'connect')
    def foreign_keys(connection,_): connection.execute('PRAGMA foreign_keys=ON')
    Base.metadata.create_all(engine)
    sessions=sessionmaker(engine,expire_on_commit=False)
    monkeypatch.setattr('app.main.Session',sessions)
    monkeypatch.delenv('TRUSTED_PROXY_IPS',raising=False)
    monkeypatch.setenv('STORAGE_PATH',str(tmp_path/'files'))
    monkeypatch.setattr('app.main.storage',Storage())
    def override():
        with sessions() as session:
            try: yield session; session.commit()
            except IntegrityError:
                session.rollback()
                from fastapi import HTTPException
                raise HTTPException(409,'conflict')
    app.dependency_overrides[db]=override
    with sessions.begin() as s:
        s.add_all([User(username='admin',password=password_hash('test-password'),role='admin'),
                   User(username='editor',password=password_hash('test-password'),role='editor'),
                   User(username='viewer',password=password_hash('test-password'),role='viewer')])
    with TestClient(app,client=('192.0.2.10',12345),raise_server_exceptions=False) as c:
        c.sessions=sessions
        yield c
    app.dependency_overrides.clear()
    engine.dispose()

def login(c,name='admin'):
    response=c.post('/auth/login',json={'username':name,'password':'test-password'})
    assert response.status_code==200,response.text
    return {'Authorization':'Bearer '+response.json()['token'],'User-Agent':'Mozilla/5.0 (Windows NT 10.0) Chrome/130.0','X-Device-ID':'test-browser-profile'}

def create_part(c,headers,code='X',supply='MAKE',**kwargs):
    r=c.post('/parts',headers=headers,json=dict(code=code,name='نام '+code,supply=supply,**kwargs))
    assert r.status_code==200,r.text
    return r.json()

def events(c,headers,**filters):
    r=c.get('/audit',headers=headers,params=filters)
    assert r.status_code==200,r.text
    return r.json()

def test_changes_metadata_rollback_and_precise_values(client):
    a=login(client)
    x=create_part(client,{**a,'X-Forwarded-For':'203.0.113.99'})
    y=create_part(client,a,'Y','BUY')
    row=events(client,a,entity_type='part',action='create',part_id=x['id'])['items'][0]
    assert row['username']=='admin' and row['role']=='admin'
    assert row['ip_address']=='192.0.2.10' # Never trust a client-supplied forwarding header.
    assert row['device_id']=='test-browser-profile' and 'Chrome' in row['user_agent']
    assert row['request_id'] and row['occurred_at'].endswith('+00:00')
    assert row['before'] is None and row['after']['name']=='نام X'
    renamed={k:x[k] for k in ('code','name','supply','unit','active','description','category_id')}
    renamed['name']='نام جدید'
    assert client.put('/parts/'+str(x['id']),headers=a,json=renamed).status_code==200
    row=events(client,a,entity_type='part',action='update')['items'][0]
    assert row['before']['name']=='نام X' and row['after']['name']=='نام جدید'
    assert row['changed_fields']==['name']
    # A no-op save must not pretend that data changed.
    assert client.put('/parts/'+str(x['id']),headers=a,json=renamed).status_code==200
    assert events(client,a,entity_type='part',action='update')['total']==1
    assert client.put(f"/parts/{x['id']}/bom",headers=a,json={'component_part_id':y['id'],'quantity':'0.000000000000000003'}).status_code==200
    bom=events(client,a,entity_type='bom')['items'][0]
    assert bom['after']['parent_part_label']=='X — نام جدید'
    assert bom['after']['component_part_label']=='Y — نام Y'
    assert bom['after']['quantity']=='3E-18'
    assert events(client,a,part_id=y['id'],entity_type='bom')['total']==1
    assert client.delete('/bom/'+bom['entity_id'],headers=a).status_code==200
    deleted=events(client,a,entity_type='bom',action='delete')['items'][0]
    assert deleted['after'] is None and deleted['before']['component_part_id']==y['id']
    # A failed create cannot leave either a part or a successful create event behind.
    assert client.post('/parts',headers=a,json={'code':'bad','name':'bad','category_id':98765}).status_code==404
    assert not client.get('/parts?q=bad',headers=a).json()['items']
    assert events(client,a,entity_type='part',q='bad')['total']==0
    assert events(client,a,action='failed')['total']>=1

def test_categories_documents_users_reports_and_permissions(client):
    a=login(client);v=login(client,'viewer');e=login(client,'editor')
    root=client.post('/categories',headers=a,json={'name':'گروه'}).json()
    child=client.post('/categories',headers=a,json={'name':'زیرگروه','parent_id':root['id']}).json()
    assert client.put('/categories/'+str(child['id']),headers=a,json={'name':'زیرگروه جدید','parent_id':None}).status_code==200
    row=events(client,a,entity_type='category',action='update')['items'][0]
    assert row['before']['parent_label']=='گروه' and row['after']['parent_id'] is None
    x=create_part(client,a,category_id=root['id'])
    assert events(client,a,entity_type='part')['items'][0]['username']=='admin'
    assert client.post('/reports/preview',headers=v,json={'part_id':x['id'],'quantity':2}).status_code==200
    assert client.post('/reports/excel',headers=v,json={'part_id':x['id'],'quantity':2}).status_code==200
    for action in ('preview','export'):
        row=events(client,a,entity_type='report',action=action)['items'][0]
        assert row['username']=='viewer' and row['details']['quantity']=='2'
    r=client.post(f"/parts/{x['id']}/documents",headers=a,data={'title':'نقشه','kind':'PDF'},files={'file':('drawing.pdf',b'%PDF-test','application/pdf')})
    assert r.status_code==200,r.text
    doc=r.json()
    assert client.put('/documents/'+str(doc['id']),headers=a,json={'title':'نقشه جدید','kind':'PDF'}).status_code==200
    assert client.get(f"/documents/{doc['id']}/download",headers=v).status_code==200
    assert client.delete('/documents/'+str(doc['id']),headers=a).status_code==200
    history=events(client,a,entity_type='document',part_id=x['id'])['items']
    assert {row['action'] for row in history}=={'create','update','delete','download'}
    assert client.post('/users',headers=a,json={'username':'=danger','password':'secret-new-password','role':'viewer'}).status_code==200
    users=events(client,a,entity_type='user')['items']
    assert users[0]['after']['username']=='=danger' and 'password' not in users[0]['after']
    all_data=json.dumps(events(client,a,size=100),ensure_ascii=False)
    assert 'secret-new-password' not in all_data and 'test-password' not in all_data
    assert 'scrypt' not in all_data and doc['key'] not in all_data and a['Authorization'][7:] not in all_data
    for headers in (v,e):
        assert client.get('/audit',headers=headers).status_code==403
        assert client.get('/audit/export',headers=headers).status_code==403
    assert events(client,a,username='viewer',action='denied')['total']>=1
    exported=client.get('/audit/export',headers=a,params={'entity_type':'user'})
    assert exported.status_code==200
    rows=list(csv.DictReader(io.StringIO(exported.content.decode('utf-8-sig'))))
    assert any(row['entity_label']=="'=danger" for row in rows)

def test_authentication_search_dates_and_logout(client):
    a=login(client)
    assert client.post('/auth/login',json={'username':'admin','password':'WRONG-NEVER-LOG'}).status_code==401
    row=events(client,a,action='login_failed')['items'][0]
    assert row['username']=='anonymous' and row['details']['status_code']==401
    assert 'WRONG-NEVER-LOG' not in json.dumps(row)
    create_part(client,a)
    assert events(client,a,username='admin',ip='192.0.2.10',q='test-browser-profile',entity_type='part')['total']==1
    assert events(client,a,start='2099-01-01T00:00:00Z')['total']==0
    assert client.get('/audit',headers=a,params={'start':'2030-01-01','end':'2020-01-01'}).status_code==400
    assert client.get('/audit',headers=a,params={'size':101}).status_code==422
    assert client.get('/audit',headers=a,params={'page':0}).status_code==422
    assert client.post('/auth/logout',headers=a).status_code==200
    assert client.get('/parts',headers=a).status_code==401
    b=login(client)
    assert events(client,b,action='logout')['total']==1

def test_configured_proxy_chain(client,monkeypatch):
    a=login(client)
    monkeypatch.setenv('TRUSTED_PROXY_IPS','192.0.2.10/32, 192.0.2.20/32')
    create_part(client,{**a,'X-Forwarded-For':'203.0.113.123, 198.51.100.8, 192.0.2.20'})
    assert events(client,a,entity_type='part')['items'][0]['ip_address']=='198.51.100.8'

def test_catalog_is_complete_and_includes_uncategorized_archived_parts(client):
    a=login(client)
    cat=client.post('/categories',headers=a,json={'name':'دسته'}).json()
    x=create_part(client,a,category_id=cat['id'])
    y=create_part(client,a,'Y','BUY')
    create_part(client,a,'Z','BUY',active=False)
    assert client.put(f"/parts/{x['id']}/bom",headers=a,json={'component_part_id':y['id'],'quantity':'2.5'}).status_code==200
    result=client.get('/catalog',headers=a).json()
    assert len(result['parts'])==3 and len(result['categories'])==1 and len(result['lines'])==1
    assert {p['code'] for p in result['parts']}=={'X','Y','Z'}
    assert result['lines'][0]['quantity'].startswith('2.5')
    assert all('password' not in p and 'document_count' in p for p in result['parts'])

def test_audit_failure_rolls_back_business_write(client,monkeypatch):
    a=login(client)
    import app.audit as audit
    original=audit.record
    def fail_record(session,action,entity_type,*args,**kwargs):
        if entity_type=='part': raise RuntimeError('audit storage failure')
        return original(session,action,entity_type,*args,**kwargs)
    monkeypatch.setattr(audit,'record',fail_record)
    assert client.post('/parts',headers=a,json={'code':'rollback','name':'rollback'}).status_code==500
    with client.sessions() as s:
        assert s.scalar(select(Part).where(Part.code=='rollback')) is None

def test_append_only_database_and_orm_guards(client):
    a=login(client)
    bind=client.sessions.kw['bind']
    migration_path=Path(__file__).parents[1]/'migrations/versions/002_audit.py'
    spec=importlib.util.spec_from_file_location('audit_migration',migration_path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    with bind.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            module.upgrade()
    with client.sessions() as s:
        row=s.scalar(select(AuditEvent));row.username='forged'
        with pytest.raises(ValueError,match='append-only'):s.commit()
    for stmt in (update(AuditEvent).values(username='forged'),delete(AuditEvent)):
        with pytest.raises(IntegrityError,match='append-only'):
            with bind.begin() as connection:connection.execute(stmt)
    assert events(client,a,action='login')['total']==1

def test_actor_context_does_not_leak_between_requests(client):
    admin=login(client);editor=login(client,'editor')
    # Independent requests must never inherit the previous actor or profile ID.
    with ThreadPoolExecutor(2) as pool:
        futures=[pool.submit(create_part,client,{**admin,'X-Device-ID':'admin-browser'},'A'),
                 pool.submit(client.post,'/changes',headers={**editor,'X-Device-ID':'editor-browser'},json={'entity_type':'part','payload':{'fields':{'code':'B','name':'B'}}})]
        for future in futures: future.result()
    rows=events(client,admin,entity_type='part')['items']
    assert {(r['username'],r['device_id']) for r in rows}=={('admin','admin-browser')}
    drafts=events(client,admin,entity_type='change_request',action='draft_created')['items']
    assert {(r['username'],r['device_id']) for r in drafts}=={('editor','editor-browser')}
    assert request_context.get() is None
