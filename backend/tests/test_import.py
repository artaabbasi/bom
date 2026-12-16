import json
from sqlalchemy import select
from app.models import Part, Category, Document, ChangeRequest
from test_audit import client,login,create_part

def send(c,h,body,files=()):
 return c.post('/catalog/import',headers=h,data={'manifest':json.dumps(body)},files=[('files',(name,content)) for name,content in files])
def tree(mode='direct'):
 return {'mode':mode,'nodes':[{'key':'root','kind':'category','fields':{'name':'Root'}},{'key':'root/P','parent':'root','kind':'part','fields':{'name':'Part','code':'P'}}],'documents':[{'node':'root/P','title':'Drawing','kind':'نقشه','drawing':'D1','revision':'B'}]}
def test_direct_draft_permissions_and_mapping(client):
 a=login(client);e=login(client,'editor');v=login(client,'viewer')
 assert send(client,e,tree(),[('a.pdf',b'a')]).status_code==403
 assert send(client,v,tree('draft'),[('a.pdf',b'a')]).status_code==403
 r=send(client,a,tree(),[('a.pdf',b'a')]);assert r.status_code==200,r.text
 with client.sessions() as s:
  p=s.scalar(select(Part));cat=s.scalar(select(Category));doc=s.scalar(select(Document))
  assert p.category_id==cat.id and doc.part_id==p.id and doc.drawing=='D1' and doc.revision=='B'
  assert all(row.direct for row in s.scalars(select(ChangeRequest)))
 assert send(client,a,tree(),[('a.pdf',b'a')]).status_code==409
 body=tree('draft');body['nodes'][0]['fields']['name']='Draft root';body['nodes'][1]['fields']['code']='D'
 r=send(client,e,body,[('b.pdf',b'b')]);assert r.status_code==200,r.text
 ids=[item['id'] for item in r.json()['items']]
 for id in ids:
  r=client.post(f'/changes/{id}/submit',headers=e,json={'version':1});assert r.status_code==200,r.text
 # Parent must be approved first, with no partial publication.
 assert client.post(f'/changes/{ids[1]}/approve',headers=a,json={'version':2}).status_code==409
 for id in ids:
  r=client.post(f'/changes/{id}/approve',headers=a,json={'version':2});assert r.status_code==200,r.text
 with client.sessions() as s:
  p=s.scalar(select(Part).where(Part.code=='D'));assert p.category_id
  assert s.scalar(select(Document).where(Document.part_id==p.id)).original=='b.pdf'

def test_atomic_validation_and_existing_document_snapshot(client):
 a=login(client);e=login(client,'editor');p=create_part(client,a)
 body=tree();body['documents']*=2
 r=send(client,a,body,[('a.pdf',b'a'),('a.pdf',b'b')]);assert r.status_code==400,r.text
 assert client.get('/categories',headers=a).json()==[]
 body=tree();r=send(client,a,body,[('bad.exe',b'bad')]);assert r.status_code==400
 assert client.get('/categories',headers=a).json()==[]
 doc={'node':'part','title':'One','kind':'سند'}
 body={'mode':'direct','part_id':p['id'],'documents':[doc]}
 r=send(client,a,body,[('one.pdf',b'one')]);assert r.status_code==200,r.text
 body={'mode':'draft','part_id':p['id'],'documents':[dict(doc,title='Two')]}
 r=send(client,e,body,[('two.pdf',b'two')]);assert r.status_code==200,r.text
 id=r.json()['items'][0]['id'];row=client.get(f'/changes/{id}',headers=e).json()
 assert len(row['payload']['documents'])==2
 r=client.post(f'/changes/{id}/submit',headers=e,json={'version':1});assert r.status_code==200,r.text
 r=client.post(f'/changes/{id}/approve',headers=a,json={'version':2});assert r.status_code==200,r.text
 assert len(client.get(f"/parts/{p['id']}/documents",headers=a).json())==2

def test_empty_folders_invalid_mapping_and_batch_duplicate_codes(client):
 a=login(client)
 body={'mode':'direct','nodes':[{'key':'empty','kind':'category','fields':{'name':'Empty'}}]}
 r=send(client,a,body);assert r.status_code==200,r.text
 body=tree();body['documents'][0]['node']='root'
 r=send(client,a,body,[('a.pdf',b'a')]);assert r.status_code==400,r.text
 assert client.get('/parts',headers=a).json()['total']==0
 assert len(client.get('/categories',headers=a).json())==1
 body=tree();body['documents']=[];body['nodes'].append({'key':'root/Q','parent':'root','kind':'part','fields':{'code':'P','name':'Duplicate'}})
 r=send(client,a,body);assert r.status_code==409,r.text
 assert client.get('/parts',headers=a).json()['total']==0
