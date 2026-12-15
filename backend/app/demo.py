"""Non-destructive, persistent customer presentation dataset (not a manufacturing BOM)."""
from decimal import Decimal
from pathlib import Path
import hashlib
from sqlalchemy import select
from .models import Category, Part, BOMLine, Document
from .audit import record

ROOT = 'ES12-DEMO-000'
CATALOG_URL = 'https://library.e.abb.com/public/907f3c1fd37445ed966f6a2583e21da9/LE_EK6%20%28EN%29%202009.04.02.pdf'
PRODUCT_URL = 'https://electrification.us.abb.com/products/switches-disconnects/ek6-iec-indoor-grounding-switch'
DISCLAIMER = 'BOM نمایشی و برآوردی؛ کد داخلی؛ قطعه یا نقشه تأییدشده ABB نیست. مقادیر برای نمایش مدیریت BOM هستند و مبنای ساخت، خرید قطعه جایگزین یا تأیید ایمنی نیستند.'

# code suffix, Persian name, category, supply, unit, engineering assumption
PARTS = [
 ('000','ارت‌سوئیچ سه‌پل ۱۲ کیلوولت — نمونه ارائه','product','MAKE','دستگاه','مرجع مستند: ABB EK6-1212-210، کاتالوگ 1VLC000025 Rev.2، صفحه ۲: ولتاژ ۱۲ kV، تحمل ضربه ۷۵ kV، تحمل کوتاه‌مدت ۴۰ kA برای ۳ s، وصل اتصال کوتاه ۱۲۰ kA peak، فاصله پل‌ها ۲۱۰ mm. این مقادیر فقط مشخصات مدل مرجع هستند؛ عملکرد نمونه داخلی آزمون نشده است.'),
 ('100','زیرمونتاژ شاسی و تکیه‌گاه','assembly','MAKE','مجموعه','یک شاسی مشترک برای سه پل؛ وزن مواد مصرفی تخمینی است.'),
 ('200','زیرمونتاژ پل اتصال زمین','assembly','MAKE','مجموعه','برای هر دستگاه سه پل یکسان در نظر گرفته شده است؛ کنتاکت ثابت در دامنه این BOM است.'),
 ('300','زیرمونتاژ محور و یاتاقان','assembly','MAKE','مجموعه','محور مشترک با دو تکیه‌گاه؛ ابعاد و جزئیات اتصال باید طراحی شوند.'),
 ('400','زیرمونتاژ مکانیزم فنری','assembly','MAKE','مجموعه','مدل مفهومی مکانیزم بسته‌شدن سریع؛ مشخصات فنر و قفل تعیین نشده است.'),
 ('500','زیرمونتاژ رابط دستی تابلو','assembly','MAKE','مجموعه','دسته، نشانگر و رابط اینترلاک فرضی؛ اینترلاک کامل تابلو خارج از دامنه است.'),
 ('110','صفحه پایه شکل‌داده‌شده','fabricated','MAKE','عدد','برش، خم و پوشش فرضی؛ نقشه ساخت ندارد. ورودی ورق به کیلوگرم و شامل پرت تخمینی است.'),
 ('120','براکت جانبی شکل‌داده‌شده','fabricated','MAKE','عدد','دو براکت مشابه؛ بدون ابعاد ساخت مصوب.'),
 ('210','تیغه متحرک مسی','fabricated','MAKE','عدد','ورودی شینه بر حسب متر؛ سطح مقطع و پوشش تعیین نشده و ظرفیت جریان تأیید نشده است.'),
 ('220','کنتاکت ثابت مسی','fabricated','MAKE','عدد','قطعه مسی ماشین‌کاری‌شده فرضی؛ جزئیات فشار تماس و آبکاری تعیین نشده است.'),
 ('310','محور ماشین‌کاری‌شده','fabricated','MAKE','عدد','ورودی میلگرد فولادی بر حسب متر؛ قطر و تلرانس طراحی نشده است.'),
 ('410','اهرم مکانیزم','fabricated','MAKE','عدد','قطعه ورقی شکل‌داده‌شده فرضی؛ هندسه و استحکام باید تأیید شوند.'),
 ('RM01','ورق فولادی خام — مصرف وزنی','material','BUY','کیلوگرم','گرید و ضخامت در این برآورد تعیین نشده است.'),
 ('RM02','شینه مسی خام — مصرف طولی','material','BUY','متر','سطح مقطع و گرید خرید هنوز تعیین نشده؛ مصرف طولی صرفاً برای نمایش اعشار است.'),
 ('RM03','میلگرد فولادی خام — مصرف طولی','material','BUY','متر','قطر و گرید خرید نیازمند طراحی است.'),
 ('P01','رابط مسی انعطاف‌پذیر هر پل','purchased','BUY','عدد','یک رابط آماده برای هر پل؛ ظرفیت جریان تعیین نشده است.'),
 ('P02','طوقه تثبیت محور','purchased','BUY','عدد','کد داخلی اقلام خرید؛ سایز متناسب با محور پس از طراحی انتخاب می‌شود.'),
 ('P03','بوش محور','purchased','BUY','عدد','جنس و ابعاد بوش تعیین نشده است.'),
 ('P04','پین اتصال مکانیزم','purchased','BUY','عدد','پین آماده فرضی؛ قطر و تلرانس تعیین نشده است.'),
 ('P05','مجموعه فنر مکانیزم','purchased','BUY','مجموعه','نرخ فنر، انرژی و طول کار تعیین نشده است.'),
 ('P06','زبانه و قفل مکانیزم','purchased','BUY','مجموعه','قطعه خرید مفهومی؛ طراحی ایمن مکانیزم خارج از دامنه نمونه است.'),
 ('P07','دسته عملکرد دستی','purchased','BUY','عدد','رابط عملکرد دستی فرضی؛ گشتاور تعیین نشده است.'),
 ('P08','نشانگر باز / بسته','purchased','BUY','عدد','نشانگر مکانیکی؛ وضعیت واقعی تجهیز را تضمین نمی‌کند.'),
 ('P09','رابط مکانیکی اینترلاک','purchased','BUY','مجموعه','فقط رابط نمایشی؛ جایگزین اینترلاک آزمون‌شده تابلو نیست.'),
 ('P10','پلاک شناسایی نمونه ارائه','purchased','BUY','عدد','پلاک با عبارت نمونه نمایشی؛ فاقد ادعای آزمون یا نام تجاری سازنده.'),
 ('P11','هادی اتصال شاسی به شینه ارت تابلو','purchased','BUY','متر','طول برآوردی؛ سطح مقطع، سرکابل و نحوه اتصال باید در طراحی تعیین شوند.'),
 ('F01','پیچ شش‌گوش M8×25 — انتخاب نمایشی','fastener','BUY','عدد','نام استانداردی اقلام عمومی؛ کلاس مقاومتی و پوشش باید تأیید شوند. کد، داخلی است.'),
 ('F02','مهره شش‌گوش M8','fastener','BUY','عدد','انتخاب نمایشی؛ گرید و پوشش تعیین نشده است.'),
 ('F03','واشر تخت M8','fastener','BUY','عدد','انتخاب نمایشی؛ سری ابعادی و جنس تعیین نشده است.'),
 ('F04','پیچ شش‌گوش M6×20 — انتخاب نمایشی','fastener','BUY','عدد','انتخاب نمایشی؛ کلاس مقاومتی و پوشش باید تأیید شوند.'),
 ('F05','مهره شش‌گوش M6','fastener','BUY','عدد','انتخاب نمایشی؛ گرید و پوشش تعیین نشده است.'),
 ('F06','واشر تخت M6','fastener','BUY','عدد','انتخاب نمایشی؛ سری ابعادی و جنس تعیین نشده است.'),
]

# All factors are demonstration estimates, in the component's unit per ONE parent unit.
LINES = [
 ('000','100','1'),('000','200','3'),('000','300','1'),('000','400','1'),('000','500','1'),('000','P10','1'),
 ('100','110','1'),('100','120','2'),('100','F01','4'),('100','F02','4'),('100','F03','8'),
 ('110','RM01','2.4'),('120','RM01','0.18'),
 ('200','210','1'),('200','220','1'),('200','P01','1'),('200','F01','4'),('200','F02','4'),('200','F03','8'),
 ('210','RM02','0.24'),('220','RM02','0.08'),
 ('300','310','1'),('300','P02','2'),('300','P03','2'),('300','P04','2'),('310','RM03','0.62'),
 ('400','410','1'),('400','P05','1'),('400','P06','1'),('400','P04','2'),('400','F04','4'),('400','F05','4'),('400','F06','8'),
 ('410','RM01','0.22'),
 ('500','P07','1'),('500','P08','1'),('500','P09','1'),('500','P11','0.35'),('500','F04','2'),('500','F05','2'),('500','F06','4'),
]

CATEGORIES = [
 ('root','صنعت تابلو برق',None),
 ('product','محصولات — ارت‌سوئیچ','root'),
 ('assembly','زیرمونتاژها','root'),
 ('fabricated','قطعات ساختنی','root'),
 ('material','مواد اولیه','root'),
 ('purchased','قطعات خریدنی و مکانیزم','root'),
 ('fastener','پیچ، مهره و اتصالات','root'),
]

def code(suffix):
    return 'ES12-DEMO-' + suffix

def seed_demo_order(session, username):
    """Optional sample order: requires an existing account, never creates credentials."""
    from .models import User, ProductionOrder
    from .orders_api import OrderInput, save
    user=session.scalar(select(User).where(User.username==username,User.role=='admin'))
    if not user:raise ValueError('ابتدا مدیر را با CLI بسازید؛ نام کاربری مدیر را مشخص کنید.')
    if session.scalar(select(ProductionOrder.id).where(ProductionOrder.order_number=='DEMO-ES12-SCHEDULE-01')):return False
    parts={p.code:p for p in session.scalars(select(Part).where(Part.code.in_([code('000'),code('200')])))}
    if len(parts)!=2:raise ValueError('ابتدا seed کاتالوگ نمایشی را اجرا کنید.')
    data=OrderInput(order_number='DEMO-ES12-SCHEDULE-01',title='برنامه ارت‌سوئیچ با دو موعد و مجموعه پل اضافی',
                    customer_name='ارائه مشتری — نمونه داخلی',notes=DISCLAIMER,
                    stages=[dict(part_id=parts[code('000')].id,quantity='10',due_date='2026-12-25',label='نوبت اول'),
                            dict(part_id=parts[code('000')].id,quantity='10',due_date='2027-01-04',label='نوبت دوم'),
                            dict(part_id=parts[code('200')].id,quantity='3',due_date='2026-12-25',label='مجموعه پل اضافی')])
    save(data,user,session)
    return True

def seed_demo(session, storage):
    """Populate only an empty catalog. Existing customer data is never overwritten."""
    existing = set(session.scalars(select(Part.code)))
    if existing:
        if existing == {code(p[0]) for p in PARTS}:
            return False
        raise ValueError('کاتالوگ خالی نیست؛ seed داده موجود را تغییر نمی‌دهد. راهنمای DEMO_DATA.md را ببینید.')
    if session.scalar(select(Category.id).limit(1)) is not None:
        raise ValueError('دسته‌بندی موجود است؛ seed فقط روی کاتالوگ خالی اجرا می‌شود.')
    categories = {}
    for key, name, parent in CATEGORIES:
        item = Category(name=name, parent_id=categories[parent].id if parent else None)
        session.add(item); session.flush(); categories[key] = item
    parts = {}
    for suffix, name, category, supply, unit, detail in PARTS:
        item = Part(code=code(suffix), name=name, category_id=categories[category].id,
                    supply=supply, unit=unit, description=detail+'\n'+DISCLAIMER)
        session.add(item); session.flush(); parts[suffix] = item
    for parent, child, quantity in LINES:
        session.add(BOMLine(parent_part_id=parts[parent].id, component_part_id=parts[child].id,
                            quantity=Decimal(quantity), note='برآورد نمایشی R1؛ مقدار به واحد جزء برای یک واحد والد؛ فاقد نقشه ساخت مصوب.'))
    session.flush()
    from io import BytesIO
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active; ws.title = 'راهنما و منابع'
    for row in [
        ['شرح','مقدار'],['وضعیت',DISCLAIMER],['کد محصول داخلی',ROOT],
        ['مدل مرجع واقعی — جدا از نمونه داخلی','ABB EK6-1212-210'],
        ['منبع مشخصات','1VLC000025 Rev.2 en 2009.04.02، صفحه ۲؛ بررسی ۲۰۲۶/۱۲/۱۵'],
        ['پیوند کاتالوگ',CATALOG_URL],['صفحه رسمی محصول',PRODUCT_URL],
        ['ولتاژ نامی مرجع (kV)',12],['تحمل ضربه مرجع (kV)',75],
        ['تحمل کوتاه‌مدت مرجع (kA rms)',40],['مدت اتصال کوتاه مرجع (s)',3],
        ['جریان وصل مرجع (kA peak)',120],['فاصله پل مرجع (mm)',210],
        ['حدود مستندات','فقط مشخصات فوق مستند سازنده‌اند؛ ساختار، مواد، کدها، تعدادها و سایز پیچ‌ها برآورد داخلی هستند.'],
        ['دامنه','مجموعه سه‌پل، شاسی، مکانیزم و رابط دستی؛ کابین تابلو، تجهیزات ولتاژ و آزمون نوع خارج از دامنه‌اند.'],
        ['معنای کامل بودن گزارش','فقط همه اقلام MAKE دارای فرزند هستند؛ کامل بودن طراحی مهندسی یا ایمنی را نشان نمی‌دهد.'],
        ['معنای مقدارها','ضریب مصرف جزء برای یک واحد والد؛ مواد دارای پرت تخمینی‌اند. جمع مواد با وزن کاتالوگ مقایسه یا تأیید نشده است.'],
        ['بازنگری','R1 — نمونه ارائه؛ بدون قیمت، موجودی یا سفارش واقعی'],
    ]: ws.append(row)
    ws = wb.create_sheet('فهرست اقلام'); ws.append(['کد داخلی','نام','تأمین','واحد','فرض / توضیح'])
    for suffix,name,_,supply,unit,detail in PARTS: ws.append([code(suffix),name,supply,unit,detail])
    ws = wb.create_sheet('روابط BOM'); ws.append(['والد','جزء','ضریب مصرف','واحد جزء','وضعیت'])
    for parent,child,quantity in LINES:
        ws.append([code(parent),code(child),float(quantity),parts[child].unit,'برآورد نمایشی R1'])
    from openpyxl.styles import Alignment
    for ws in wb:
        ws.sheet_view.rightToLeft=True; ws.freeze_panes='A2'
        for col in ws.columns: ws.column_dimensions[col[0].column_letter].width=42
        for row in ws:
            for cell in row: cell.alignment=Alignment(wrap_text=True,vertical='top')
    out = BytesIO(); wb.save(out)
    attach_document(session, storage, parts['000'].id, 'راهنمای نمونه، مشخصات مستند و BOM برآوردی — R1',
                    'مشخصات فنی', 'ES12-DEMO-R1.xlsx', out.getvalue())
    catalog = Path(__file__).parent.parent/'demo_resources'/'ABB-EK6-1VLC000025-Rev2-2009.pdf'
    if catalog.is_file():
        attach_document(session, storage, parts['000'].id, 'کاتالوگ واقعی ABB EK6 — فقط مرجع مشخصات؛ BOM داخلی نیست',
                        'کاتالوگ', catalog.name, catalog.read_bytes(), drawing='1VLC000025', revision='Rev.2 / 2009.04.02')
    record(session,'create','catalog',ROOT,'ورود نمونه ارائه ارت‌سوئیچ',
           details={'dataset':'earthing-switch-R1','parts':len(PARTS),'bom_lines':len(LINES),'disclaimer':DISCLAIMER})
    return True

def attach_document(session, storage, part_id, title, kind, filename, content, drawing='ES12-DEMO', revision='R1'):
    key = hashlib.sha256(content).hexdigest()[:48]
    directory = Path(storage); directory.mkdir(parents=True,exist_ok=True)
    (directory/key).write_bytes(content)
    session.add(Document(part_id=part_id,title=title,kind=kind,original=filename,key=key,
                         size=len(content),drawing=drawing,revision=revision))
