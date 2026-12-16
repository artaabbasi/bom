# کارگاه — مدیریت قطعات و BOM

FastAPI / SQLAlchemy / Alembic، React / TypeScript / Vite و Excel با openpyxl. مستندات API در http://localhost:8000/docs و پنل در http://localhost:5173 قرار می‌گیرند.

نتیجه تست‌های اجراشده و محدودیت‌های محیط در [VALIDATION.md](VALIDATION.md) ثبت شده است. مسیرهای پنل `/login`، `/parts`، `/categories`، `/reports` و `/users` هستند.

## اجرا با Docker

از ریشه پروژه، `.env.example` را به `.env` کپی کنید و رمز تصادفی محلی را در هر دو متغیر رمز و URL جایگزین کنید. سپس:

```powershell
docker compose up --build -d
docker compose exec backend python -m app.cli admin --username admin
docker compose exec backend python -m app.cli seed
docker compose exec backend pytest -q
```

ادمین رمز ثابت ندارد؛ CLI رمز را بدون نمایش دریافت می‌کند. seed روی کاتالوگ خالی نمونه ارت‌سوئیچ `ES12-DEMO-000` را می‌سازد و اجرای دوباره، داده موجود نمونه را بازنویسی نمی‌کند. کاتالوگ دیگر را تغییر نمی‌دهد. مشخصات مرجع، فرض‌های BOM، منابع و بازیابی داده قبلی در [DEMO_DATA.md](DEMO_DATA.md) آمده است. viewer فقط خواندن/دانلود/گزارش دارد و editor ایجاد و ویرایش قطعه، BOM، اسناد و دسته‌بندی را به صورت پیش‌نویس ثبت می‌کند؛ اعمال پس از تأیید admin است. مدیر ویرایش مستقیم با سابقه و مدیریت کاربران دارد. گردش کار در [CHANGES.md](CHANGES.md) توضیح داده شده است. نشست‌ها ۸ ساعت اعتبار دارند؛ توکن به‌صورت هش در DB و در sessionStorage مرورگر ذخیره می‌شود.

## اجرا بدون Docker (توسعه)

Python 3.12+ و Node 22+ لازم است:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
cd backend
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m app.cli admin
..\.venv\Scripts\python.exe -m app.cli seed
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

در ترمینال دوم:

```powershell
cd frontend
npm install
npm run dev
```

بدون DATABASE_URL، فایل `backend/bom.db` و پوشه خصوصی `backend/storage` استفاده می‌شوند. برای PostgreSQL متغیر DATABASE_URL را پیش از migration و اجرای backend تنظیم کنید. فایل `.env` را Compose می‌خواند؛ اجرای مستقیم، متغیرهای محیط shell را می‌خواند.

## اعتبارسنجی

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -q
cd ../frontend
npm run build
```

تست‌ها شامل محاسبه مشترک چندشاخه، اعشار، عمق ۱۱۰۰، BOM ناقص، هر دو شیت Excel و smoke API برای ورود، ایجاد قطعه، BOM، گزارش و مجوز فایل هستند. تست PostgreSQL با `TEST_POSTGRES_URL` یک DB اختصاصی تست لازم دارد.

منطق گزارش از route جداست. مقدار ذخیره‌شده NUMERIC(38,18) و محاسبه Decimal با دقت ۱۰۰ رقم است. خروجی Excel در مرز نمایش تا ۶ رقم اعشار گرد می‌شود و سلول‌های کمّی عددی‌اند. متن‌های شروع‌شونده با علائم فرمول escape می‌شوند. ریشه در جمع نیاز وارد نمی‌شود. سقف REPORT_MAX_ROWS پیش‌فرض ۱۰۰۰۰ است و عبور از آن خطا می‌دهد. محدودیت قراردادی عمق وجود ندارد. قفل advisory تراکنشی PostgreSQL، ویرایش گراف، تغییر مشخصات مؤثر قطعات و خواندن گزارش را سری می‌کند؛ برای MVP سازگاری گزارش با همین قفل تضمین می‌شود. SQLite تنها برای اجرای تک‌پردازه توسعه است.

API ذخیره رابطه PUT است: همان زوج والد/جزء مقدار قبلی را ویرایش می‌کند؛ قید یکتا مانع ایجاد رابطه تکراری در DB است. حذف قطعه ارائه نشده؛ آرشیو کنترل‌شده استفاده می‌شود. تغییر دسته مستقل از محاسبه است.

پسوندها با ALLOWED_EXTENSIONS (فهرست جداشده با کاما)، اندازه با MAX_UPLOAD_BYTES و مسیر خصوصی با STORAGE_PATH قابل تنظیم‌اند. فایل‌ها از طریق API دارای احراز هویت و به صورت attachment دریافت می‌شوند. برای نسخه تولیدی، اسکن بدافزار، HTTPS و کنترل نرخ ورود باید در لایه استقرار اضافه شوند.

## بکاپ

برای نقطه بازیابی سازگار ابتدا سرویس backend را متوقف کنید، سپس DB و volume اسناد را با هم نگه دارید:

```powershell
docker compose stop backend
docker compose exec -T db pg_dump -U bom -d bom -Fc -f /tmp/bom.dump
docker compose cp db:/tmp/bom.dump ./bom.dump
docker compose cp backend:/data/files ./files-backup
docker compose start backend
```

بازیابی DB با `pg_restore -U bom -d bom --clean --if-exists /tmp/bom.dump` در container DB و کپی محتوای files-backup به `/data/files` با backend متوقف انجام می‌شود. در اجرای SQLite، با backend متوقف از bom.db و storage هم‌زمان کپی بگیرید. فایل بکاپ و اسناد را خارج از Git نگه دارید.

امکانات جدید تاریخچه فعالیت‌ها و نمای درختی، دامنه ثبت، IP و شناسه مرورگر و نتیجه بررسی در [AUDIT.md](AUDIT.md) توضیح داده شده‌اند. مسیرهای جدید پنل `/audit` و `/explorer` هستند. برای اجرای مستقیم Uvicorn از `--no-proxy-headers` استفاده کنید؛ تنظیم پراکسی مورد اعتماد در AUDIT.md آمده است.

بخش `/reports` اکنون «سفارش و تولید» است: هر سفارش چند محصول و چند مرحله با مقدار و موعد مستقل دارد. نیازها به شکل ماتریس موعدها و گروه‌های محصول/بخش مصرف نمایش داده می‌شوند. Excel شش‌شیتی و سفارش نمایشی دو موعدی آماده‌اند؛ جزئیات API، migration `005`، پشتیبان و کنترل‌ها در [ORDERS.md](ORDERS.md) آمده‌اند. گزارش‌های قبلی در بخش جمع‌شونده پایین همین صفحه حفظ شده‌اند.

ورودی همه تاریخ‌ها سوییچ شمسی/میلادی دارد؛ خروجی‌ها هر دو تقویم و مقدارهای حداکثر دو اعشار را نشان می‌دهند. [راهنما و کنترل‌ها](CALENDARS.md).

## سفارش نمایشی قابل بازسازی

پس از ساخت مدیر و اجرای seed، از پوشه backend دستور `python -m app.cli demo-order --username admin` را اجرا کنید. سفارش سه‌مرحله‌ای با دو موعد ثابت نمونه ساخته می‌شود؛ حساب یا رمز آزمایشی ساخته نمی‌شود و اجرای دوباره سفارش موجود را تغییر نمی‌دهد.

فایل‌های `.env`، پایگاه کاربران، نشست‌ها، فایل‌های runtime و backupها در Git قرار نمی‌گیرند.

## لانچر مستقل ویندوز

راهنمای اجرا، محل داده‌ها و ساخت فایل اجرایی در [launcher/README.md](launcher/README.md) آمده است.
