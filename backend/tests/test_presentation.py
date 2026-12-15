from datetime import date,timedelta
from decimal import Decimal
from io import BytesIO
import pytest
from jalaali import Jalaali
from openpyxl import load_workbook
from app.presentation import jalali_day,dual_day,validate_day,display_number
from app.orders import calculate_order,order_excel
from app.bom import excel
from test_orders import graph

def test_calendar_leap_and_roundtrip():
    vectors=[(date(2025,3,20),'1403/12/30'),(date(2025,3,21),'1404/01/01'),(date(2026,12,25),'1405/10/04'),(date(2000,2,29),'1378/12/10')]
    for day,expected in vectors:assert jalali_day(day)==expected
    for n in range(800):
        day=date(2023,1,1)+timedelta(days=n);j=Jalaali.to_jalaali(day.year,day.month,day.day);g=Jalaali.to_gregorian(j['jy'],j['jm'],j['jd'])
        assert day==date(g['gy'],g['gm'],g['gd'])
    assert not Jalaali.is_valid_jalaali_date(1404,12,30)
    assert Jalaali.is_valid_jalaali_date(1403,12,30)
    for bad in [date(1,1,1),date(9999,1,1)]:
        with pytest.raises(ValueError):validate_day(bad)
    assert dual_day('2026-12-25')=='شمسی: 1405/10/04 | میلادی: 2026/12/25'

def test_rounding_is_only_at_output_boundary_and_excel_remains_numeric():
    parts,lines=graph()
    # Two .004 kg requirements must aggregate to .008 first, then display as .01.
    r=calculate_order(parts,lines,[dict(part_id=2,quantity='.02',due_date='2026-12-25'),dict(part_id=2,quantity='.02',due_date='2027-01-04')])
    raw={x['code']:x['total'] for x in r['totals']};assert raw['CU']==Decimal('.008')
    order=dict(order_number='DECIMAL',title='test',customer_name='',notes='',version=1,updated_at='2026-12-15T12:00:00+00:00')
    wb=load_workbook(BytesIO(order_excel(r,order)))
    rows={row[0].value:row for row in wb['نیاز به تفکیک موعد'].iter_rows(min_row=6,min_col=2)}
    assert [c.value for c in rows['CU'][4:7]]==[0,0,.01]
    assert all(c.data_type=='n' for c in rows['CU'][4:7])
    assert raw['CU']==Decimal('.008')
    assert display_number(Decimal('1.005'))==1.01
    assert display_number(Decimal('-1.235'))==-1.24
    for ws in wb:
        assert all('دامنه' not in str(c.value) for row in ws for c in row)
        for row in ws:
            for c in row:
                if isinstance(c.value,float):assert Decimal(str(c.value)).as_tuple().exponent>=-2
    for ws,coordinate in [(wb['مراحل تولید'],'H6'),(wb['نیاز به تفکیک موعد'],'F5'),(wb['جزئیات نیاز'],'C6'),(wb['ساختار BOM'],'C6'),(wb['سفارش'],'C10')]:
        c=ws[coordinate];assert c.is_date
        assert 'شمسی:' in c.number_format and 'میلادی:' in c.number_format
    assert wb['جزئیات نیاز'].max_column==6 # A gutter, B:F data; the redundant column is gone.
