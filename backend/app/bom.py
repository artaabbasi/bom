import os
from collections import defaultdict
from decimal import Decimal, localcontext
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from datetime import date, datetime, timezone
from .presentation import display_number, dual_date_format

def calculate(parts, lines, root, quantity):
    if root not in parts or parts[root].supply != 'MAKE' or not quantity.is_finite() or quantity <= 0:
        raise ValueError('قطعه ساختنی و مقدار مثبت لازم است')
    graph = defaultdict(list)
    for line in lines: graph[line.parent_part_id].append(line)
    rows, totals, missing = [], {}, set()
    stack = [(root, quantity, [root], 0, None, Decimal(1))]
    with localcontext() as ctx:
        ctx.prec = 100
        while stack:
            pid, need, path, level, parent, factor = stack.pop()
            p = parts[pid]
            warning = 'BOM ناقص' if p.supply == 'MAKE' and not graph[pid] else ''
            if warning: missing.add(p.code)
            rows.append(dict(level=level, path=' / '.join(parts[x].code for x in path), parent=parts[parent].code if parent else '', code=p.code, name=p.name, factor=factor, need=need, unit=p.unit, supply=p.supply, warning=warning))
            if len(rows) > int(os.getenv('REPORT_MAX_ROWS','10000')): raise ValueError('تعداد مسیرهای گزارش از سقف مجاز عبور کرد')
            if parent:
                if pid not in totals: totals[pid] = dict(code=p.code,name=p.name,supply=p.supply,unit=p.unit,total=Decimal(0),warning=warning)
                totals[pid]['total'] += need
            for line in reversed(graph[pid]):
                child = line.component_part_id
                if child in path: raise ValueError('چرخه: ' + ' → '.join(parts[x].code for x in path+[child]))
                stack.append((child, need*line.quantity, path+[child], level+1, pid, line.quantity))
    return dict(title='نیاز ناخالص تولید', rows=rows, totals=list(totals.values()), incomplete=bool(missing), missing=sorted(missing))

def excel(report, order=None):
    wb = Workbook(); ws = wb.active; ws.title = 'ساختار BOM'
    ws.append([report['title'], 'ناقص' if report['incomplete'] else 'کامل', ', '.join(report['missing'])])
    ws.append(['سطح','مسیر','والد','جزء','ضریب مصرف','نیاز در شاخه','واحد','نوع','هشدار'])
    def safe(v):
        if isinstance(v, (Decimal,float,int)): return display_number(v)
        return "'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v
    for r in report['rows']: ws.append([safe(r[k]) for k in ('level','path','parent','code','factor','need','unit','supply','warning')])
    ws = wb.create_sheet('جمع نیاز'); ws.append(['کد','نام','نوع تأمین','واحد','مقدار کل','هشدار'])
    for r in report['totals']: ws.append([safe(r[k]) for k in ('code','name','supply','unit','total','warning')])
    if order:
        ws=wb.create_sheet('مشخصات سفارش',0)
        ws.append(['گزارش تولید و مشخصات سفارش'])
        labels={'id':'شماره گزارش','customer_name':'سفارش‌دهنده','order_number':'شماره سفارش','due_date':'موعد تحویل','part_code':'کد محصول','part_name':'نام محصول','quantity':'تعداد تولید','username':'تهیه‌کننده','created_at':'زمان ثبت (UTC)','notes':'یادداشت سفارش'}
        for key,label in labels.items():
            value=order.get(key,'')
            if value and key=='due_date':value=date.fromisoformat(value)
            if value and key=='created_at':value=datetime.fromisoformat(value).replace(tzinfo=timezone.utc).astimezone(timezone.utc).replace(tzinfo=None)
            if value and key=='quantity':value=Decimal(str(value))
            ws.append([label,safe(value or '—')])
        ws.column_dimensions['B'].width=60
        for row in ws:
            for cell in row:cell.alignment=Alignment(horizontal='right',vertical='top',wrap_text=True)
        ws['A1'].font=Font(bold=True,color='FFFFFF',size=14)
        ws['A1'].fill=PatternFill('solid',fgColor='14665E')
    for ws in wb:
        ws.sheet_view.rightToLeft=True; ws.freeze_panes='A3'
        for col in ws.columns:
            if not (ws.title=='مشخصات سفارش' and col[0].column_letter=='B'):ws.column_dimensions[col[0].column_letter].width=24
    # Keep the legacy sheet layout and values, while improving new exports.
    from openpyxl.styles import Border, Side
    from openpyxl.worksheet.page import PageMargins
    from openpyxl.workbook.properties import CalcProperties
    wb.calculation=CalcProperties(calcMode='autoNoTable',iterate=True,iterateCount=100,iterateDelta=.001)
    for ws in wb:
        ws.sheet_view.showGridLines=False
        ws.sheet_properties.tabColor='14665E'
        header=2 if ws.title=='ساختار BOM' else 1
        for row in ws:
            ws.row_dimensions[row[0].row].height=30
            for c in row:
                c.font=Font(name='Tahoma',size=10,color='243746')
                c.alignment=Alignment(horizontal='right',vertical='center',wrap_text=True)
                if c.row>header and c.row%2==0:c.fill=PatternFill('solid',fgColor='EAF4F1')
                if isinstance(c.value,(float,int)):c.number_format='#,##0' if float(c.value).is_integer() else '#,##0.##'
                if isinstance(c.value,date):
                    ws.column_dimensions[c.column_letter].width=max(ws.column_dimensions[c.column_letter].width or 0,56)
                    c.number_format=dual_date_format(c.value)+(' hh:mm "UTC"' if isinstance(c.value,datetime) else '')
                    ws.row_dimensions[c.row].height=42
        for c in ws[header]:
            c.font=Font(name='Tahoma',size=10,bold=True,color='FFFFFF')
            c.fill=PatternFill('solid',fgColor='14665E')
            c.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
        if ws.title!='مشخصات سفارش':
            ws.auto_filter.ref=f'A{header}:{ws.cell(ws.max_row,ws.max_column).coordinate}'
            ws.column_dimensions['B'].width=56
        else:ws.column_dimensions['B'].width=85
        ws.page_setup.orientation='landscape';ws.page_setup.fitToWidth=1;ws.page_setup.fitToHeight=0
        ws.sheet_properties.pageSetUpPr.fitToPage=True
        ws.page_margins=PageMargins(left=.25,right=.25,top=.25,bottom=.25)
        ws.print_title_rows=f'1:{header}';ws.print_area=ws.dimensions
    out=BytesIO(); wb.save(out); return out.getvalue()
