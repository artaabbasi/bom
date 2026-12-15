from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from decimal import Decimal
from sqlalchemy import select
from app.models import ChangeRequest, ChangeEvent, User, Part, Category, Document
from app.main import password_hash
from test_audit import client, login, create_part

def ok(response):
    assert response.status_code==200,response.text
    return response.json()
def draft(c,h,kind='part',id=None,fields=None):
    body={'entity_type':kind,'entity_id':id}
    if fields:body['payload']={'fields':fields}
    return ok(c.post('/changes',headers=h,json=body))
def save(c,h,r,payload):return ok(c.put(f"/changes/{r['id']}",headers=h,json={'version':r['version'],'payload':payload,'note':'درخواست آزمایشی'}))
def submit(c,h,r):return ok(c.post(f"/changes/{r['id']}/submit",headers=h,json={'version':r['version']}))
def decision(c,h,r,action='approve',note='بررسی شد'):
    return c.post(f"/changes/{r['id']}/{action}",headers=h,json={'version':r['version'],'note':note})

def test_permissions_all_live_write_paths_and_private_ownership(client):
    a=login(client);e=login(client,'editor');v=login(client,'viewer')
    p=create_part(client,a);cat=ok(client.post('/categories',headers=a,json={'name':'گروه'}))
    doc=ok(client.post(f"/parts/{p['id']}/documents",headers=a,data={'title':'نقشه','kind':'PDF'},files={'file':('a.pdf',b'%PDF-test')}))
    for method,url,body in [('POST','/parts',{'code':'Z','name':'Z'}),('PUT',f"/parts/{p['id']}",{'code':'X','name':'changed'}),
                            ('POST','/categories',{'name':'bad'}),('PUT',f"/categories/{cat['id']}",{'name':'bad'}),
                            ('DELETE',f"/categories/{cat['id']}",None),('PUT',f"/parts/{p['id']}/bom",{'component_part_id':p['id'],'quantity':'1'}),
                            ('DELETE','/bom/1',None),('POST','/catalog/move',{'entity_type':'part','entity_id':p['id'],'parent_id':cat['id']}),
                            ('PUT',f"/documents/{doc['id']}",{'title':'bad','kind':'PDF'}),('DELETE',f"/documents/{doc['id']}",None)]:
        assert client.request(method,url,headers=e,json=body).status_code==403,(method,url)
    assert client.post(f"/parts/{p['id']}/documents",headers=e,data={'title':'bad','kind':'PDF'},files={'file':('a.pdf',b'test')}).status_code==403
    assert client.get('/changes',headers=v).status_code==403
    assert client.post('/changes',headers=v,json={'entity_type':'part'}).status_code==403
    r=draft(client,e,id=p['id'])
    with client.sessions.begin() as s:s.add(User(username='other',password=password_hash('test-password'),role='editor'))
    other=login(client,'other')
    assert client.get(f"/changes/{r['id']}",headers=other).status_code==403
    assert client.put(f"/changes/{r['id']}",headers=other,json={'version':r['version'],'payload':r['payload']}).status_code==403
    assert client.get('/changes',headers=other).json()==[]
    assert decision(client,e,r).status_code==403
    assert client.put(f"/changes/{r['id']}",headers=a,json={'version':r['version'],'payload':r['payload']}).status_code==409

def test_create_update_both_types_isolation_history_and_rejection(client):
    a=login(client);e=login(client,'editor');v=login(client,'viewer')
    cat=draft(client,e,'category',fields={'name':'گروه پیشنهادی'})
    assert client.get('/categories',headers=v).json()==[]
    cat=submit(client,e,cat);cat=ok(decision(client,a,cat));cid=cat['entity_id']
    r=draft(client,e,fields={'code':'DRAFT','name':'قطعه پیشنهادی','category_id':cid})
    assert client.get('/parts',headers=v).json()['total']==0
    assert not client.get('/catalog',headers=v).json()['parts']
    r=submit(client,e,r)
    assert client.put(f"/changes/{r['id']}",headers=e,json={'version':r['version'],'payload':r['payload']}).status_code==409
    r=ok(decision(client,a,r));pid=r['entity_id']
    assert client.get(f'/parts/{pid}',headers=v).json()['name']=='قطعه پیشنهادی'
    for kind,id,new_name in [('part',pid,'قطعه اصلاح شده'),('category',cid,'گروه اصلاح شده')]:
        update=draft(client,e,kind,id);payload=deepcopy(update['payload']);payload['fields']['name']=new_name
        update=save(client,e,update,payload);update=submit(client,e,update)
        assert client.get('/parts/'+str(pid) if kind=='part' else '/categories',headers=v).status_code==200
        update=ok(decision(client,a,update));assert update['before']['fields']['name']!=new_name
        assert update['after']['fields']['name']==new_name and update['reviewer_name']=='admin'
    rejected=submit(client,e,draft(client,e,id=pid))
    assert decision(client,a,rejected,'reject','').status_code==400
    rejected=ok(decision(client,a,rejected,'reject','نیاز به اصلاح'))
    assert rejected['after'] is None and rejected['review_note']=='نیاز به اصلاح'
    assert decision(client,a,rejected).status_code==409
    history=ok(client.get(f"/changes/{r['id']}",headers=e))
    assert [x['action'] for x in history['events']]==['draft_created','submitted','approved']
    assert history['before'] is None and history['after']['fields']['code']=='DRAFT'
    assert len(ok(client.get('/changes?status=approved',headers=e)))==4

def test_atomic_bom_documents_and_staged_files(client):
    a=login(client);e=login(client,'editor');v=login(client,'viewer')
    child=create_part(client,a,'CHILD','BUY');p=create_part(client,a)
    r=draft(client,e,id=p['id']);payload=deepcopy(r['payload']);payload['fields']['name']='مجموعه جدید'
    payload['bom']=[{'component_part_id':child['id'],'quantity':'0.123456789','note':'دقیق'}]
    r=save(client,e,r,payload)
    r=ok(client.post(f"/changes/{r['id']}/files",headers=e,data={'version':r['version']},files={'file':('draft.pdf',b'%PDF-staged')}))
    uid=r['payload']['documents'][0]['upload_id']
    assert client.get(f"/parts/{p['id']}/documents",headers=v).json()==[]
    assert client.get(f"/changes/{r['id']}/files/{uid}",headers=v).status_code==403
    assert client.get(f"/parts/{p['id']}/bom",headers=v).json()==[]
    r=submit(client,e,r);r=ok(decision(client,a,r))
    assert abs(Decimal(client.get(f"/parts/{p['id']}/bom",headers=v).json()[0]['quantity'])-Decimal('0.123456789')) < Decimal('1e-16')
    assert r['payload']['bom'][0]['quantity']=='0.123456789'
    docs=client.get(f"/parts/{p['id']}/documents",headers=v).json();assert len(docs)==1
    assert client.get(f"/documents/{docs[0]['id']}/download",headers=v).content==b'%PDF-staged'
    # Metadata is part of the same draft, without changing the existing file.
    edit=draft(client,e,id=p['id']);edit['payload']['documents'][0]['title']='عنوان جدید'
    edit=save(client,e,edit,edit['payload']);edit=submit(client,e,edit);ok(decision(client,a,edit))
    assert client.get(f"/parts/{p['id']}/documents",headers=v).json()[0]['title']=='عنوان جدید'
    # Failed approval rolls back fields, BOM and approval state together.
    bad=draft(client,e,id=p['id']);bad['payload']['fields']['name']='MUST-ROLLBACK';bad['payload']['bom'][0]['component_part_id']=p['id']
    bad=save(client,e,bad,bad['payload']);bad=submit(client,e,bad)
    assert decision(client,a,bad).status_code==400
    assert client.get(f"/parts/{p['id']}",headers=v).json()['name']=='مجموعه جدید'
    assert client.get(f"/changes/{bad['id']}",headers=e).json()['status']=='submitted'
    assert len(client.get(f"/parts/{p['id']}/documents",headers=v).json())==1

def test_conflicts_unique_codes_parent_cycles_and_revalidation(client):
    a=login(client);e=login(client,'editor')
    p=create_part(client,a);r=submit(client,e,draft(client,e,id=p['id']))
    fields={k:p[k] for k in r['payload']['fields']};fields['name']='مدیر تغییر داد'
    ok(client.put(f"/parts/{p['id']}",headers=a,json=fields))
    assert decision(client,a,r).status_code==409
    duplicate=submit(client,e,draft(client,e,fields={'code':'X','name':'تکراری'}))
    assert decision(client,a,duplicate).status_code==409
    root=ok(client.post('/categories',headers=a,json={'name':'root'}));child=ok(client.post('/categories',headers=a,json={'name':'child','parent_id':root['id']}))
    cyc=draft(client,e,'category',root['id']);cyc['payload']['fields']['parent_id']=child['id'];cyc=save(client,e,cyc,cyc['payload']);cyc=submit(client,e,cyc)
    assert decision(client,a,cyc).status_code==400
    missing=submit(client,e,draft(client,e,fields={'code':'MISSING','name':'bad','category_id':9999}))
    assert decision(client,a,missing).status_code==404
    assert not client.get('/parts?q=MISSING',headers=a).json()['items']
    # Existing constraints are rechecked at approval, including component activation.
    target=create_part(client,a,'T','BUY');r=draft(client,e,id=p['id']);r['payload']['bom']=[{'component_part_id':target['id'],'quantity':'2'}]
    r=save(client,e,r,r['payload']);r=submit(client,e,r)
    fields={k:target[k] for k in r['payload']['fields']};fields['active']=False
    ok(client.put(f"/parts/{target['id']}",headers=a,json=fields))
    assert decision(client,a,r).status_code==400

def test_double_approval_and_parallel_draft_version_are_safe(client):
    a=login(client);e=login(client,'editor');r=submit(client,e,draft(client,e,fields={'code':'ONCE','name':'یک بار'}))
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda _:decision(client,a,r),range(2)))
    assert sorted(x.status_code for x in results)==[200,409]
    assert client.get('/parts?q=ONCE',headers=a).json()['total']==1
    events=client.get(f"/changes/{r['id']}",headers=e).json()['events']
    assert sum(x['action']=='approved' for x in events)==1
    r=draft(client,e,'category',fields={'name':'همزمان'})
    def update(name):return client.put(f"/changes/{r['id']}",headers=e,json={'version':r['version'],'payload':{'fields':{'name':name}}})
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(update,['A','B']))
    assert sorted(x.status_code for x in results)==[200,409]

def test_admin_direct_history_and_noop(client):
    a=login(client);p=create_part(client,a)
    rows=client.get('/changes?status=approved',headers=a).json()
    assert len(rows)==1 and rows[0]['direct'] and rows[0]['reviewer_name']=='admin'
    assert rows[0]['before'] is None and rows[0]['after']['fields']['code']=='X'
    fields=rows[0]['payload']['fields'];ok(client.put(f"/parts/{p['id']}",headers=a,json=fields))
    assert len(client.get('/changes',headers=a).json())==1
    fields['name']='ویرایش مستقیم';ok(client.put(f"/parts/{p['id']}",headers=a,json=fields))
    rows=client.get('/changes',headers=a).json();assert len(rows)==2
    assert rows[0]['before']['fields']['name']=='نام X' and rows[0]['after']['fields']['name']=='ویرایش مستقیم'

def test_revert_still_conflicts_and_demo_order_seed_is_idempotent(client):
    a=login(client);e=login(client,'editor');p=create_part(client,a)
    r=submit(client,e,draft(client,e,id=p['id']))
    fields=deepcopy(r['payload']['fields']);fields['name']='temporary'
    ok(client.put(f"/parts/{p['id']}",headers=a,json=fields))
    ok(client.put(f"/parts/{p['id']}",headers=a,json=r['payload']['fields']))
    assert decision(client,a,r).status_code==409
    assert client.get(f"/changes/{r['id']}",headers=e).json()['created_at'].endswith('+00:00')
    from app.demo import seed_demo_order
    # No fixed account is made by the optional order seed.
    create_part(client,a,'ES12-DEMO-000');create_part(client,a,'ES12-DEMO-200')
    with client.sessions() as s:
        assert seed_demo_order(s,'admin') is True
        assert seed_demo_order(s,'admin') is False
        assert len(list(s.scalars(select(User))))==3

def test_migration_adds_workflow_without_changing_existing_data(tmp_path):
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, text
    from app.db import Base
    engine=create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    excluded={'change_requests','change_events','change_uploads'}
    Base.metadata.create_all(engine,tables=[t for t in Base.metadata.sorted_tables if t.name not in excluded])
    spec=importlib.util.spec_from_file_location('workflow_migration',Path(__file__).parents[1]/'migrations/versions/006_change_requests.py')
    migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO categories(id,name,parent_id) VALUES(1,'existing',NULL)"))
        with Operations.context(MigrationContext.configure(conn)):migration.upgrade()
        assert conn.scalar(text('SELECT name FROM categories WHERE id=1'))=='existing'
        assert conn.scalar(text('SELECT count(*) FROM change_requests'))==0
    engine.dispose()
