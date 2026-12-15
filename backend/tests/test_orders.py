from datetime import date
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace as P
import pytest
from openpyxl import load_workbook
from sqlalchemy import select
from app.models import ProductionOrder, ProductionReport
from app.orders import calculate_order
from test_audit import client, login, create_part, events

def graph():
    parts={i:P(id=i,code=code,name=code,unit=unit,supply=supply,active=True) for i,code,unit,supply in
           [(1,'X','دستگاه','MAKE'),(2,'Y','مجموعه','MAKE'),(3,'SCREW','عدد','BUY'),(4,'CU','کیلوگرم','BUY')]}
    lines=[P(parent_part_id=p,component_part_id=c,quantity=Decimal(q)) for p,c,q in [(1,2,'1'),(1,3,'2'),(2,3,'3'),(2,4,'.2')]]
    return parts,lines

def totals(rows):return {r['code']:Decimal(r['total']) for r in rows}

def test_order_aggregation_same_product_two_dates_and_shared_components(monkeypatch):
    parts,lines=graph()
    stages=[dict(part_id=1,quantity='10',due_date='2027-01-04'),dict(part_id=1,quantity='10',due_date='2026-12-25'),dict(part_id=2,quantity='3',due_date='2026-12-25')]
    r=calculate_order(parts,lines,stages)
    assert not r['incomplete']
    assert totals(r['totals'])=={'Y':Decimal(20),'SCREW':Decimal(109),'CU':Decimal('4.6')}
    assert [b['due_date'] for b in r['by_date']]==['2026-12-25','2027-01-04']
    assert totals(r['by_date'][0]['totals'])['SCREW']==59
    assert totals(r['by_date'][1]['totals'])['SCREW']==50
    assert {p['code']:p['quantity'] for p in r['products']}=={'X':20,'Y':3}
    assert [s['quantity'] for s in r['stages']]==[10,10,3]
    monkeypatch.setenv('REPORT_MAX_ROWS','6')
    with pytest.raises(ValueError,match='سقف'):calculate_order(parts,lines,stages)

def test_order_fractional_precision_incomplete_and_invalid_inputs():
    parts,lines=graph()
    r=calculate_order(parts,lines,[dict(part_id=1,quantity='0.123456789123456789',due_date=date(2026,12,25))])
    assert totals(r['totals'])['SCREW']==Decimal('.617283945617283945')
    r=calculate_order(parts,[],[dict(part_id=1,quantity='1',due_date='2026-12-25')])
    assert r['incomplete'] and r['missing']==['X']
    for bad in ['0','-1','NaN','Infinity']:
        with pytest.raises(ValueError):calculate_order(parts,lines,[dict(part_id=1,quantity=bad,due_date='2026-12-25')])
    with pytest.raises(ValueError):calculate_order(parts,lines,[dict(part_id=1,quantity='1',due_date='2026-02-30')])
    parts[1].active=False
    with pytest.raises(ValueError):calculate_order(parts,lines,[dict(part_id=1,quantity='1',due_date='2026-12-25')])

def test_date_product_branch_aggregation_conserves_materials_without_double_counting():
    parts,lines=graph()
    stages=[dict(part_id=1,quantity='10',due_date='2026-12-25'),dict(part_id=1,quantity='.5',due_date='2026-12-25'),dict(part_id=2,quantity='3',due_date='2026-12-25'),dict(part_id=1,quantity='10',due_date='2027-01-04')]
    r=calculate_order(parts,lines,stages)
    first=r['by_date'][0];products={p['code']:p for p in first['products']}
    assert products['X']['quantity']==Decimal('10.5') and products['X']['stage_indices']==[1,2]
    assert products['Y']['quantity']==3
    branch={b['code']:b for b in products['X']['sections']}
    assert totals(branch['Y']['totals'])['SCREW']==Decimal('31.5')
    assert totals(branch['SCREW']['totals'])['SCREW']==21
    for bucket in r['by_date']:
        scoped={}
        for product in bucket['products']:
            for section in product['sections']:
                codes=[x['code'] for x in section['totals']]
                assert len(codes)==len(set(codes))
                for item in section['totals']:
                    if item['supply']=='BUY':scoped[item['code']]=scoped.get(item['code'],Decimal(0))+item['total']
        assert scoped=={x['code']:x['total'] for x in bucket['totals'] if x['supply']=='BUY'}
    for item in r['totals']:
        assert sum((totals(b['totals']).get(item['code'],Decimal(0)) for b in r['by_date']),Decimal(0))==item['total']

def setup_order(c):
    admin=login(c)
    x=create_part(c,admin,'X');y=create_part(c,admin,'Y');screw=create_part(c,admin,'SCREW','BUY',unit='عدد')
    for p,ch,q in [(x,y,'2'),(y,screw,'3')]:assert c.put(f"/parts/{p['id']}/bom",headers=admin,json={'component_part_id':ch['id'],'quantity':q}).status_code==200
    data=dict(order_number='PO-1',title='تولید تابلو',customer_name='=1+1',notes='نمونه نمایشی',stages=[dict(part_id=x['id'],quantity='10',due_date='2026-12-25',label='مرحله اول'),dict(part_id=x['id'],quantity='10',due_date='2027-01-04',label='مرحله دوم'),dict(part_id=y['id'],quantity='3',due_date='2026-12-25',label='مجموعه اضافی')])
    return admin,x,y,screw,data

def test_order_api_edit_persistence_snapshot_permissions_and_legacy(client):
    admin,x,y,screw,data=setup_order(client);viewer=login(client,'viewer')
    legacy=client.post('/reports',headers=admin,json={'part_id':x['id'],'quantity':1}).json()
    before=client.get(f"/reports/history/{legacy['id']}/excel",headers=admin).content
    preview=client.post('/orders/preview',headers=admin,json=data)
    assert preview.status_code==200,preview.text
    assert client.get('/orders',headers=admin).json()['total']==0
    response=client.post('/orders',headers=admin,json=data);assert response.status_code==200,response.text
    saved=response.json();id=saved['id']
    assert saved['version']==1 and saved['stage_count']==3
    assert totals(saved['result']['totals'])['SCREW']==129
    with client.sessions() as s:
        assert s.get(ProductionOrder,id).stages[1]['due_date']=='2027-01-04'
        assert s.get(ProductionReport,legacy['id']) is not None
    assert client.get('/orders',headers=viewer).json()['total']==0
    assert client.get(f'/orders/{id}',headers=viewer).status_code==403
    assert client.get(f'/orders/{id}/excel',headers=viewer).status_code==403
    assert client.put(f'/orders/{id}',headers=viewer,json={**data,'version':1}).status_code==403
    assert client.get('/orders',headers=admin,params={'q':'PO-1'}).json()['total']==1
    assert client.post('/orders',headers=admin,json=data).status_code==409
    # BOM edits do not change a saved order until that order is explicitly saved again.
    client.put(f"/parts/{y['id']}/bom",headers=admin,json={'component_part_id':screw['id'],'quantity':'4'})
    assert totals(client.get(f'/orders/{id}',headers=admin).json()['result']['totals'])['SCREW']==129
    updated={**data,'version':1,'stages':[{**data['stages'][0],'quantity':'5','due_date':'2026-12-28'},data['stages'][1]]}
    response=client.put(f'/orders/{id}',headers=admin,json=updated);assert response.status_code==200,response.text
    assert response.json()['version']==2
    assert totals(response.json()['result']['totals'])['SCREW']==120
    assert response.json()['first_due_date']=='2026-12-28'
    assert client.put(f'/orders/{id}',headers=admin,json=updated).status_code==409
    assert client.get(f"/reports/history/{legacy['id']}/excel",headers=admin).content==before
    assert events(client,admin,entity_type='order',action='update')['total']==1

def test_order_excel_typed_dates_numbers_formatting_and_formula_safety(client):
    admin,x,y,screw,data=setup_order(client)
    response=client.post('/orders',headers=admin,json=data);assert response.status_code==200,response.text
    id=response.json()['id'];raw=client.get(f'/orders/{id}/excel',headers=admin).content
    wb=load_workbook(BytesIO(raw))
    assert wb.sheetnames==['سفارش','مراحل تولید','نیاز به تفکیک موعد','جمع نیاز','جزئیات نیاز','ساختار BOM']
    stages=wb['مراحل تولید']
    assert stages['F6'].value==10 and stages['F6'].data_type=='n'
    assert stages['H6'].value.date()==date(2026,12,25)
    assert stages['H7'].value.date()==date(2027,1,4)
    rows={r[0].value:r for r in wb['جمع نیاز'].iter_rows(min_row=6,min_col=2)}
    assert rows['SCREW'][4].value==129
    for ws in wb:
        assert ws.sheet_view.rightToLeft and not ws.sheet_view.showGridLines
        assert ws['B5'].fill.fgColor.rgb.endswith('334155')
        assert ws['B2'].font.sz==14
        assert ws.page_setup.orientation=='landscape'
        if ws.title not in ('سفارش','جزئیات نیاز','ساختار BOM'):assert ws.auto_filter.ref
        if ws.title!='سفارش':assert ws.freeze_panes==('F6' if ws.title=='نیاز به تفکیک موعد' else 'D6')
        assert all(cell.data_type!='f' for row in ws for cell in row)
    assert wb['سفارش']['C8'].value=="'=1+1"
    assert wb['سفارش'].sheet_view.pane is None
    assert all(selection.pane is None for selection in wb['سفارش'].sheet_view.selection)
    matrix=wb['نیاز به تفکیک موعد']
    assert matrix['F5'].value.date()==date(2026,12,25)
    assert matrix['G5'].value.date()==date(2027,1,4)
    matrix_rows={r[0].value:r for r in matrix.iter_rows(min_row=6,min_col=2)}
    assert [c.value for c in matrix_rows['SCREW'][4:7]]==[69,60,129]
    for row in matrix_rows.values():assert sum(c.value for c in row[4:6])==pytest.approx(row[6].value)
    assert matrix['H6'].border.right.style=='medium'
    for name in ('جزئیات نیاز','ساختار BOM'):
        ws=wb[name];assert ws.sheet_properties.outlinePr.summaryBelow is False
        assert max(d.outlineLevel for d in ws.row_dimensions.values())>=3
        assert any(c.border.top.style=='medium' for row in ws.iter_rows(min_row=6) for c in row)
    by_date={};due=None
    for row in wb['جزئیات نیاز'].iter_rows(min_row=6):
        if row[1].value=='موعد تولید':due=row[2].value.date();by_date[due]={}
        if row[1].value=='ماده / خریدنی':
            code=row[2].value;by_date[due][code]=by_date[due].get(code,0)+row[4].value
    assert by_date[date(2026,12,25)]['SCREW']==69
    assert by_date[date(2027,1,4)]['SCREW']==60

def test_order_input_validation_and_no_partial_write(client):
    admin,x,y,screw,data=setup_order(client)
    for field,value in [('quantity','0'),('quantity','NaN'),('due_date','2026-02-30'),('due_date',None)]:
        bad={**data,'stages':[{**data['stages'][0],field:value}]}
        assert client.post('/orders',headers=admin,json=bad).status_code==422
    assert client.post('/orders',headers=admin,json={**data,'stages':[]}).status_code==422
    assert client.post('/orders',headers=admin,json={**data,'order_number':'   '}).status_code==422
    assert client.post('/orders',headers=admin,json={**data,'stages':[{**data['stages'][0],'part_id':99999}]}).status_code==400
    assert client.get('/orders',headers=admin).json()['total']==0
