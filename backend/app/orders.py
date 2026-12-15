"""Order calculations and presentation exports. Quantities remain Decimal until export."""
import os
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, localcontext
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.worksheet.page import PageMargins
from openpyxl.workbook.properties import CalcProperties
from .bom import calculate
from .presentation import display_number, dual_date_format

def calculate_order(parts, lines, stages):
    if not stages or len(stages) > 100:
        raise ValueError('سفارش باید بین ۱ تا ۱۰۰ مرحله تولید داشته باشد')
    results, totals, dates, products, missing = [], {}, {}, {}, set()
    row_count = 0
    def add(target, rows):
        for row in rows:
            key = row['code']
            if key not in target: target[key] = {**row, 'total':Decimal(0)}
            target[key]['total'] += row['total']
    with localcontext() as ctx:
        ctx.prec = 100
        for index, stage in enumerate(stages, 1):
            pid = stage['part_id']; quantity = Decimal(str(stage['quantity']))
            due = stage['due_date']
            due = date.fromisoformat(due) if isinstance(due,str) else due
            if not isinstance(due,date): raise ValueError('موعد تولید معتبر لازم است')
            if pid not in parts or not parts[pid].active: raise ValueError('محصول فعال لازم است')
            result = calculate(parts, lines, pid, quantity)
            row_count += len(result['rows'])
            if row_count > int(os.getenv('REPORT_MAX_ROWS','10000')):
                raise ValueError('تعداد مسیرهای سفارش از سقف مجاز عبور کرد')
            root = parts[pid]; due_key = due.isoformat()
            item = dict(index=index, label=stage.get('label',''), part_id=pid, code=root.code,
                        name=root.name, unit=root.unit, quantity=quantity, due_date=due_key, **result)
            results.append(item); missing.update(result['missing'])
            add(totals,result['totals'])
            bucket = dates.setdefault(due_key, {})
            add(bucket,result['totals'])
            if pid not in products: products[pid] = dict(part_id=pid,code=root.code,name=root.name,unit=root.unit,quantity=Decimal(0))
            products[pid]['quantity'] += quantity
    sort_rows = lambda rows: sorted(rows.values(),key=lambda r:(r['supply']!='BUY',r['code']))
    result = dict(title='برنامه تولید سفارش و نیاز ناخالص',stages=results,
                products=list(products.values()), totals=sort_rows(totals),
                by_date=[dict(due_date=due,totals=sort_rows(dates[due])) for due in sorted(dates)],
                incomplete=bool(missing),missing=sorted(missing),path_count=row_count)
    return with_sections(result)

def with_sections(result):
    """Aggregate ONLY matching date/product/branch/path scopes; never sum different units.

    Uses saved preorder rows rather than splitting human-readable path strings, so
    part codes containing '/' are safe. Also upgrades existing immutable snapshots.
    """
    groups={}
    with localcontext() as ctx:
        ctx.prec=100
        def add(target,row):
            code=row['code']
            if code not in target:
                target[code]={k:row[k] for k in ('code','name','unit','supply','warning')}
                target[code]['total']=Decimal(0)
            target[code]['total']+=Decimal(str(row.get('need',row.get('total'))))
        for stage in result['stages']:
            key=(stage['due_date'],stage['code'])
            if key not in groups:
                groups[key]={k:stage[k] for k in ('code','name','unit','due_date')}
                groups[key].update(quantity=Decimal(0),stage_indices=[],sections={},nodes={},totals={})
            group=groups[key];group['quantity']+=Decimal(str(stage['quantity']));group['stage_indices'].append(stage['index'])
            for row in stage['totals']:add(group['totals'],row)
            path=[];section=None
            for row in stage['rows']:
                path=path[:row['level']]+[row['code']]
                if row['level']==0:continue
                if row['level']==1:
                    section=group['sections'].setdefault(row['code'],dict(code=row['code'],name=row['name'],unit=row['unit'],supply=row['supply'],quantity=Decimal(0),totals={}))
                    section['quantity']+=Decimal(str(row['need']))
                add(section['totals'],row)
                node_key=tuple(path)
                if node_key not in group['nodes']:
                    group['nodes'][node_key]={k:row[k] for k in ('code','name','unit','supply','warning','level')}
                    group['nodes'][node_key]['need']=Decimal(0)
                group['nodes'][node_key]['need']+=Decimal(str(row['need']))
        for bucket in result['by_date']:
            bucket['products']=[]
            for (due,_),group in groups.items():
                if due!=bucket['due_date']:continue
                group['totals']=list(group['totals'].values());group['nodes']=list(group['nodes'].values())
                group['sections']=list(group['sections'].values())
                for section in group['sections']:section['totals']=list(section['totals'].values())
                bucket['products'].append(group)
    return result

def safe(value):
    if isinstance(value,(Decimal,int,float)): return display_number(value)
    if isinstance(value,str) and value.startswith(('=','+','-','@')): return "'"+value
    return value

def order_excel(result, order):
    wb = Workbook(); wb.remove(wb.active)
    wb.calculation = CalcProperties(calcMode='autoNoTable',iterate=True,iterateCount=100,iterateDelta=.001)
    wb.properties.title = 'سفارش و برنامه تولید '+order['order_number']
    wb.properties.creator = 'کارگاه'
    teal, light, slate, amber = '14665E','EAF4F1','334155','FFF1D6'
    thin = Side(style='thin',color='8AA89F')
    strong = Side(style='medium',color='416B60')
    def sheet(name, title, headers, rows, widths, numeric=(), dates=()):
        ws=wb.create_sheet(name);ws.sheet_view.rightToLeft=True;ws.sheet_view.showGridLines=False
        ws.sheet_view.zoomScale=90;ws.sheet_properties.pageSetUpPr.fitToPage=True
        ws.sheet_properties.tabColor=teal if name in ('سفارش','جمع نیاز') else '92BAB1'
        ws['B2']=title;ws['B2'].font=Font(name='Tahoma',size=14,bold=True,color=teal)
        ws['B3']=name
        for col in range(2,len(headers)+2):ws.cell(2,col).border=Border(bottom=strong)
        ws.append([]) if ws.max_row < 4 else None
        for col,heading in enumerate(headers,2):
            c=ws.cell(5,col,heading);c.fill=PatternFill('solid',fgColor=slate)
            c.font=Font(name='Tahoma',size=10,bold=True,color='FFFFFF')
            c.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
            c.border=Border(top=strong,bottom=strong,left=thin,right=thin)
            if isinstance(heading,date):c.number_format=dual_date_format(heading)
        for index,row in enumerate(rows,6):
            for col,value in enumerate(row,2):
                c=ws.cell(index,col,safe(value));c.font=Font(name='Tahoma',size=10,color='243746')
                c.alignment=Alignment(horizontal='right',vertical='center',wrap_text=True)
                if index%2==0:c.fill=PatternFill('solid',fgColor=light)
                c.border=Border(bottom=thin,left=thin,right=thin)
                if col-2 in numeric:c.number_format='#,##0' if float(c.value).is_integer() else '#,##0.##'
                if isinstance(value,date):c.number_format=dual_date_format(value)+(' hh:mm "UTC"' if isinstance(value,datetime) else '')
            ws.row_dimensions[index].height=38 if any(isinstance(v,date) for v in row) else 30
        ws.row_dimensions[2].height=28;ws.row_dimensions[3].height=18;ws.row_dimensions[5].height=42 if any(isinstance(v,date) for v in headers) else 30
        ws['B3'].font=Font(name='Tahoma',size=10,color='64748B')
        ws.column_dimensions['A'].width=2
        from openpyxl.utils import get_column_letter
        for col,width in enumerate(widths,2):
            has_date=any(isinstance(ws.cell(row,col).value,date) for row in range(5,ws.max_row+1))
            ws.column_dimensions[get_column_letter(col)].width=max(width,56) if has_date else width
        end=get_column_letter(len(headers)+1)
        ws.freeze_panes='D6';ws.auto_filter.ref=f'B5:{end}{max(5,ws.max_row)}'
        ws.print_title_rows='1:5';ws.print_options.horizontalCentered=True
        ws.page_setup.orientation='landscape';ws.page_setup.paperSize=ws.PAPERSIZE_A3 if len(headers)>8 else ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth=1;ws.page_setup.fitToHeight=0
        ws.page_margins=PageMargins(left=.25,right=.25,top=.25,bottom=.25,header=.1,footer=.1)
        ws.print_area=f'B2:{end}{ws.max_row}'
        ws.oddFooter.center.text='صفحه &P از &N';ws.oddFooter.right.text=order['order_number'].replace('&','&&')
        return ws
    metadata=[['شماره سفارش',order['order_number']],['عنوان',order['title']],['سفارش‌دهنده',order['customer_name'] or '—'],
              ['نسخه سفارش',order['version']],['آخرین ذخیره (UTC)',datetime.fromisoformat(order['updated_at']).replace(tzinfo=None) if order.get('updated_at') else '—'],
              ['وضعیت ساختار BOM','ناقص: '+', '.join(result['missing']) if result['incomplete'] else 'همه اقلام ساختنی دارای BOM هستند'],
              ['یادداشت',order['notes'] or '—']]
    ws=sheet('سفارش','سفارش '+order['order_number'],['مشخصه','مقدار'],metadata,[28,110])
    ws.freeze_panes=None;ws.auto_filter.ref=None;ws.print_title_rows=None
    # openpyxl leaves pane-specific selections behind when a freeze is removed.
    # Those orphan selections make desktop Excel repair the cover sheet view.
    from openpyxl.worksheet.views import Selection
    ws.sheet_view.selection=[Selection(activeCell='B2',sqref='B2')]
    import math
    for r in range(6,ws.max_row+1):
        value=str(ws.cell(r,3).value or '')
        ws.row_dimensions[r].height=42 if isinstance(ws.cell(r,3).value,date) else max(30,18*math.ceil(len(value)/85))
    if result['incomplete']:ws['C11'].fill=PatternFill('solid',fgColor=amber)
    rows=[]
    for s in result['stages']:
        rows.append([s['index'],s['label'] or 'مرحله '+str(s['index']),s['code'],s['name'],s['quantity'],s['unit'],date.fromisoformat(s['due_date']),'BOM ناقص' if s['incomplete'] else 'کامل'])
    sheet('مراحل تولید','محصولات و موعدهای تولید', ['مرحله','عنوان مرحله','کد محصول','محصول یا مجموعه','مقدار تولید','واحد','موعد تولید (شمسی و میلادی)','وضعیت BOM'],rows,[10,26,25,48,18,16,30,20],numeric=(4,),dates=(6,))
    result=with_sections(result)
    buckets=result['by_date'];lookup={b['due_date']:{r['code']:r['total'] for r in b['totals']} for b in buckets}
    due_rows=[]
    for r in result['totals']:
        due_rows.append([r['code'],r['name'],'خریدنی' if r['supply']=='BUY' else 'ساختنی',r['unit'],*[lookup[b['due_date']].get(r['code'],Decimal(0)) for b in buckets],r['total'],r['warning']])
    # Dates are true sortable Excel dates in the matrix column headings.
    matrix=sheet('نیاز به تفکیک موعد','مقایسه نیاز اجزا در موعدها و جمع کل', ['کد جزء','نام جزء','نوع تأمین','واحد',*[date.fromisoformat(b['due_date']) for b in buckets],'جمع کل سفارش','هشدار'],due_rows,[26,46,16,15,*([21]*len(buckets)),23,24],numeric=tuple(range(4,5+len(buckets))))
    total_column=6+len(buckets)
    for row in range(5,matrix.max_row+1):
        c=matrix.cell(row,total_column);c.border=Border(left=strong,right=strong,bottom=thin,top=strong if row==5 else Side())
        if row>5:c.fill=PatternFill('solid',fgColor='D5EAE3');c.font=Font(name='Tahoma',size=10,bold=True,color=teal)
    matrix.freeze_panes='F6'
    matrix.print_title_cols='B:E'
    if len(buckets)>5:matrix.page_setup.fitToWidth=0
    aggregate=sheet('جمع نیاز','جمع نیاز اجزای سفارش به تفکیک قلم و واحد', ['کد جزء','نام جزء','نوع تأمین','واحد','مقدار کل','هشدار'],
          [[r['code'],r['name'],'خریدنی' if r['supply']=='BUY' else 'ساختنی',r['unit'],r['total'],r['warning']] for r in result['totals']], [27,52,18,16,22,25],numeric=(4,))
    # Strong supply section boundaries; never create a numeric grand total across units.
    for ws in (matrix,aggregate):
        previous=None
        for index,row in enumerate(result['totals'],6):
            if row['supply']!=previous:
                for cell in ws[index]:
                    if cell.column>=2:
                        edge=strong if ws is matrix and cell.column==total_column else thin
                        cell.border=Border(top=strong,bottom=thin,left=edge,right=edge)
                previous=row['supply']
    for row in range(5,aggregate.max_row+1):
        cell=aggregate.cell(row,6);cell.border=Border(top=cell.border.top,bottom=thin,left=strong,right=strong)
        if row>5:cell.fill=PatternFill('solid',fgColor='D5EAE3');cell.font=Font(name='Tahoma',size=10,bold=True,color=teal)
    hierarchy_rows=[];row_roles=[];tree_rows=[];tree_roles=[]
    for bucket in buckets:
        hierarchy_rows.append(['موعد تولید',date.fromisoformat(bucket['due_date']),'',None,'']);row_roles.append(('date',0))
        tree_rows.append(hierarchy_rows[-1]);tree_roles.append(('date',0))
        for product in bucket['products']:
            hierarchy_rows.append(['محصول سفارش',product['code'],product['name'],product['quantity'],product['unit']]);row_roles.append(('product',1))
            tree_rows.append(hierarchy_rows[-1]);tree_roles.append(('product',1))
            for section in product['sections']:
                if section['supply']=='MAKE':
                    hierarchy_rows.append(['بخش مصرف / ساختنی',section['code'],section['name'],section['quantity'],section['unit']]);row_roles.append(('make',2))
                for item in section['totals']:
                    if item['supply']!='BUY':continue
                    hierarchy_rows.append(['ماده / خریدنی',item['code'],item['name'],item['total'],item['unit']])
                    row_roles.append(('buy',3 if section['supply']=='MAKE' else 2))
            for node in product['nodes']:
                tree_rows.append(['زیرمونتاژ / ساختنی' if node['supply']=='MAKE' else 'ماده / خریدنی',node['code'],node['name'],node['need'],node['unit']])
                tree_roles.append(('make' if node['supply']=='MAKE' else 'buy',node['level']+1))
    hierarchy=sheet('جزئیات نیاز','نیاز هر موعد در محصول و زیرمونتاژ مصرف‌کننده', ['سطح ساختار','موعد / کد','محصول، زیرمونتاژ یا جزء','مقدار در همین بخش','واحد'],hierarchy_rows,[25,32,58,24,16])
    tree=sheet('ساختار BOM','ساختار تجمیعی هر موعد و محصول در همه سطوح', ['سطح ساختار','موعد / کد','محصول، زیرمونتاژ یا جزء','نیاز در مسیر','واحد'],tree_rows,[25,32,58,24,16])
    for ws,roles in ((hierarchy,row_roles),(tree,tree_roles)):
        ws.auto_filter.ref=None;ws.sheet_properties.outlinePr.summaryBelow=False
        for index,(role,level) in enumerate(roles,6):
            ws.row_dimensions[index].outlineLevel=min(level,7)
            ws.row_dimensions[index].height=42 if role=='date' else 30
            ws.cell(index,4).alignment=Alignment(horizontal='right',vertical='center',wrap_text=True,indent=min(15,max(0,level-1)))
            value=ws.cell(index,5)
            if value.value is not None:value.number_format='#,##0' if float(value.value).is_integer() else '#,##0.##'
            if role=='date':ws.cell(index,3).number_format=dual_date_format(ws.cell(index,3).value)
            if role in ('date','product','make'):
                fill=teal if role=='date' else 'CBE2D9' if role=='product' else 'ECF2F0'
                for cell in ws[index]:
                    if cell.column<2:continue
                    cell.fill=PatternFill('solid',fgColor=fill)
                    cell.font=Font(name='Tahoma',size=10,bold=True,color='FFFFFF' if role=='date' else slate)
                    cell.border=Border(top=strong if role in ('date','product') else thin,bottom=thin,left=thin,right=thin)
    out=BytesIO();wb.save(out);return out.getvalue()
