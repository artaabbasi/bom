"""Live HTTP smoke check, with an ephemeral randomly credentialed account."""
import secrets
import httpx
from sqlalchemy import select
from app.db import Session
from app.models import User, Part, BOMLine, Token, ChangeRequest, ChangeEvent
from sqlalchemy import delete
from app.main import password_hash

name='smoke-'+secrets.token_hex(5); password=secrets.token_urlsafe(24)
with Session.begin() as s:
    user=User(username=name,password=password_hash(password),role='admin');s.add(user);s.flush();uid=user.id
ids=[]
try:
    with httpx.Client(base_url='http://127.0.0.1:8000',trust_env=False) as c:
        r=c.post('/auth/login',json={'username':name,'password':password});r.raise_for_status();c.headers['Authorization']='Bearer '+r.json()['token']
        for suffix,supply in [('root','MAKE'),('leaf','BUY')]:
            r=c.post('/parts',json={'code':name+suffix,'name':'تست اتصال','supply':supply});r.raise_for_status();ids.append(r.json()['id'])
        c.put(f'/parts/{ids[0]}/bom',json={'component_part_id':ids[1],'quantity':'2.5'}).raise_for_status()
        r=c.post('/reports/preview',json={'part_id':ids[0],'quantity':'10'});r.raise_for_status();assert r.json()['totals'][0]['total'] in ('25.000000000000000000',25,'25.0')
        r=c.post('/reports/excel',json={'part_id':ids[0],'quantity':'10'});r.raise_for_status();assert r.content[:2]==b'PK'
        assert c.get('/parts').status_code==200
    assert httpx.get('http://127.0.0.1:5173',trust_env=False).status_code==200
    print('Live smoke passed: login, create/read part, BOM, preview, XLSX, frontend HTTP')
finally:
    with Session.begin() as s:
        request_ids=list(s.scalars(select(ChangeRequest.id).where(ChangeRequest.owner_id==uid)))
        s.execute(delete(ChangeEvent).where(ChangeEvent.request_id.in_(request_ids)))
        s.execute(delete(ChangeRequest).where(ChangeRequest.id.in_(request_ids)))
        for l in s.scalars(select(BOMLine).where(BOMLine.parent_part_id.in_(ids))):s.delete(l)
        s.flush()
        for p in s.scalars(select(Part).where(Part.id.in_(ids))):s.delete(p)
        for t in s.scalars(select(Token).where(Token.user_id==uid)):s.delete(t)
        s.flush();s.delete(s.get(User,uid))
