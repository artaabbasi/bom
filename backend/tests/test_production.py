from io import BytesIO
from decimal import Decimal
from openpyxl import load_workbook
from sqlalchemy import select
from app.models import ProductionReport
from test_audit import client, login, create_part, events

def test_catalog_moves_preserve_fields_audit_and_reject_cycles(client):
    admin=login(client);viewer=login(client,'viewer')
    root=client.post('/categories',headers=admin,json={'name':'مکانیک'}).json()
    child=client.post('/categories',headers=admin,json={'name':'اتصالات','parent_id':root['id']}).json()
    part=create_part(client,admin,'SCREW','BUY',description='توضیح اصلی',unit='کیلوگرم')
    move={'entity_type':'part','entity_id':part['id'],'parent_id':child['id']}
    assert client.post('/catalog/move',headers=viewer,json=move).status_code==403
    result=client.post('/catalog/move',headers=admin,json=move)
    assert result.status_code==200,result.text
    assert result.json()['category_id']==child['id'] and result.json()['description']=='توضیح اصلی' and result.json()['unit']=='کیلوگرم'
    event=events(client,admin,entity_type='part',action='update')['items'][0]
    assert event['before']['category_id'] is None and event['after']['category_label']=='اتصالات'
    assert client.post('/catalog/move',headers=admin,json={'entity_type':'category','entity_id':root['id'],'parent_id':child['id']}).status_code==400
    assert client.post('/catalog/move',headers=admin,json={'entity_type':'category','entity_id':child['id'],'parent_id':child['id']}).status_code==400
    assert client.post('/catalog/move',headers=admin,json={'entity_type':'category','entity_id':child['id'],'parent_id':None}).status_code==200
    assert client.post('/catalog/move',headers=admin,json={**move,'parent_id':None}).status_code==200
    assert client.get('/parts/'+str(part['id']),headers=admin).json()['category_id'] is None
    assert client.post('/catalog/move',headers=admin,json={**move,'parent_id':99999}).status_code==404

def test_saved_excel_order_metadata_and_immutable_snapshot(client):
    admin=login(client)
    parent=create_part(client,admin,'X');child=create_part(client,admin,'LEAF','BUY')
    assert client.put(f"/parts/{parent['id']}/bom",headers=admin,json={'component_part_id':child['id'],'quantity':'2'}).status_code==200
    payload={'part_id':parent['id'],'quantity':'10','customer_name':'مشتری آزمایشی','order_number':'ORD-42','notes':'یادداشت سفارش'}
    assert client.post('/reports/preview',headers=admin,json=payload).status_code==200
    assert client.get('/reports/history',headers=admin).json()['total']==0
    exported=client.post('/reports/excel',headers=admin,json=payload)
    assert exported.status_code==200,exported.text
    history=client.get('/reports/history',headers=admin).json()
    assert history['total']==1
    saved=history['items'][0]
    assert saved['customer_name']=='مشتری آزمایشی' and saved['order_number']=='ORD-42' and saved['quantity']=='10'
    assert 'content' not in saved and 'result' not in saved
    workbook=load_workbook(BytesIO(exported.content))
    assert workbook.sheetnames==['مشخصات سفارش','ساختار BOM','جمع نیاز']
    fields={row[0].value:row[1].value for row in workbook['مشخصات سفارش'].iter_rows(min_row=2)}
    assert fields['سفارش‌دهنده']=='مشتری آزمایشی' and fields['شماره سفارش']=='ORD-42' and fields['یادداشت سفارش']=='یادداشت سفارش'
    assert client.put(f"/parts/{parent['id']}/bom",headers=admin,json={'component_part_id':child['id'],'quantity':'5'}).status_code==200
    downloaded=client.get(f"/reports/history/{saved['id']}/excel",headers=admin)
    assert downloaded.content==exported.content
    detail=client.get(f"/reports/history/{saved['id']}",headers=admin).json()
    assert Decimal(detail['result']['totals'][0]['total'])==20
    assert client.get('/reports/history',headers=admin,params={'q':'ORD-42'}).json()['total']==1
    assert client.get('/reports/history',headers=admin,params={'q':'مشتری آزمایشی'}).json()['total']==1
    assert client.get('/reports/history',headers=admin,params={'q':'نام X'}).json()['total']==1
    audit=events(client,admin,entity_type='report',action='export',part_id=parent['id'])['items'][0]
    assert audit['details']['report_id']==saved['id'] and audit['details']['order_number']=='ORD-42'

def test_reports_optional_fields_visibility_and_formula_safety(client):
    admin=login(client);viewer=login(client,'viewer');editor=login(client,'editor')
    parent=create_part(client,admin)
    assert client.post('/reports/excel',headers=viewer,json={'part_id':parent['id'],'quantity':1}).status_code==200
    mine=client.get('/reports/history',headers=viewer).json()['items'][0]
    assert mine['customer_name']==mine['order_number']==mine['notes']==''
    assert client.get('/reports/history',headers=editor).json()['total']==0
    assert client.get(f"/reports/history/{mine['id']}",headers=editor).status_code==403
    assert client.get(f"/reports/history/{mine['id']}/excel",headers=editor).status_code==403
    assert client.get(f"/reports/history/{mine['id']}/excel",headers=admin).status_code==200
    response=client.post('/reports/excel',headers=editor,json={'part_id':parent['id'],'quantity':2,'customer_name':'=1+1','notes':'@SUM(A1)'});
    assert response.status_code==200
    sheet=load_workbook(BytesIO(response.content))['مشخصات سفارش']
    assert all(cell.data_type!='f' for row in sheet for cell in row)
    assert client.get('/reports/history',headers=admin).json()['total']==2
    assert len(client.get('/reports/history',headers=admin,params={'size':1,'page':2}).json()['items'])==1
    assert client.post('/reports/excel',headers=admin,json={'part_id':parent['id'],'quantity':1,'customer_name':'x'*201}).status_code==422
    assert client.post('/reports/excel',headers=admin,json={'part_id':99999,'quantity':1}).status_code==400
    with client.sessions() as session:assert len(list(session.scalars(select(ProductionReport))))==2

def test_create_report_without_download_and_optional_deadline(client):
    admin=login(client);root=create_part(client,admin)
    response=client.post('/reports',headers=admin,json={'part_id':root['id'],'quantity':'3','customer_name':'مشتری','order_number':'PO-7','due_date':'2027-01-15','notes':'سفارش تولید'})
    assert response.status_code==200,response.text
    saved=response.json()
    assert saved['due_date']=='2027-01-15' and saved['customer_name']=='مشتری'
    history=client.get('/reports/history',headers=admin).json()
    assert history['total']==1 and history['items'][0]['due_date']=='2027-01-15'
    download=client.get(f"/reports/history/{saved['id']}/excel",headers=admin)
    assert download.status_code==200 and download.content.startswith(b'PK')
    sheet=load_workbook(BytesIO(download.content))['مشخصات سفارش']
    values={row[0].value:row[1].value for row in sheet.iter_rows(min_row=2)}
    assert values['موعد تحویل'].date().isoformat()=='2027-01-15'
    assert events(client,admin,entity_type='report',action='create')['total']==1
    assert client.post('/reports',headers=admin,json={'part_id':root['id'],'quantity':1}).json()['due_date'] is None
    assert client.post('/reports',headers=admin,json={'part_id':root['id'],'quantity':1,'due_date':'not-a-date'}).status_code==422
