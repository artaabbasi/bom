"""Self-contained Windows launcher. No credentials cross a network boundary."""
import os
import sys
from pathlib import Path

ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(ROOT / 'backend'))
DATA = Path(os.environ.get('BOM_DATA_DIR', Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'BoM'))
DATA.mkdir(parents=True, exist_ok=True)
os.environ['DATABASE_URL'] = 'sqlite:///' + (DATA / 'bom.db').as_posix()
os.environ['STORAGE_PATH'] = str(DATA / 'storage')

import ctypes
import queue
import socket
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import webbrowser
import logging
import configparser
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from logging.handlers import RotatingFileHandler
from launcher.maintenance import VERSION, full_backup, read_manifest, version_tuple, download_update, schedule_replacement

CONFIG_PATH = (Path(sys.executable).parent if getattr(sys, 'frozen', False) else ROOT) / 'launcher.ini'
SETTINGS_PATH = DATA / 'locations.json'


def save_locations(database, media, initialized=False, path=SETTINGS_PATH):
    database, media = Path(database).expanduser(), Path(media).expanduser()
    if not database.is_absolute() or not media.is_absolute():
        raise ValueError('مسیر دیتابیس و فایل‌ها باید کامل و مطلق باشد')
    if database == media or database in media.parents:
        raise ValueError('مسیر دیتابیس و پوشه فایل‌ها باید مجزا باشند')
    value = {'database': str(database), 'media': str(media), 'initialized': initialized}
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temporary, path)
    return value


def apply_locations(value):
    database, media = Path(value['database']), Path(value['media'])
    if not database.is_absolute() or not media.is_absolute():
        raise ValueError('مسیر ذخیره‌شده معتبر نیست')
    if value.get('initialized') and (not database.is_file() or not media.is_dir()):
        raise ValueError('دیتابیس یا پوشه فایل‌های قبلی در دسترس نیست؛ برای جلوگیری از ساخت داده خالی، اجرا متوقف شد')
    database.parent.mkdir(parents=True, exist_ok=True)
    media.mkdir(parents=True, exist_ok=True)
    os.environ['DATABASE_URL'] = 'sqlite:///' + database.as_posix()
    os.environ['STORAGE_PATH'] = str(media)
    logging.info('محل پایدار داده‌ها: database=%s; media=%s', database, media)
    return database


def backup_database(database):
    if not database.exists():
        return
    backup_dir = DATA / 'backups'
    backup_dir.mkdir(exist_ok=True)
    destination = backup_dir / (datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.db')
    logging.info('پشتیبان پیش از migration: %s', destination)
    with closing(sqlite3.connect(database)) as source, closing(sqlite3.connect(destination)) as target:
        source.backup(target)


def configured_port(path=CONFIG_PATH):
    config = configparser.ConfigParser()
    if not config.read(path, encoding='utf-8-sig'):
        raise ValueError(f'فایل تنظیمات پیدا نشد: {path}')
    try:
        port = config.getint('server', 'port')
        if not 1 <= port <= 65535:
            raise ValueError()
        return port
    except (ValueError, configparser.Error) as exc:
        raise ValueError('پورت در launcher.ini باید عددی بین ۱ و ۶۵۵۳۵ باشد') from exc


def bind_server(port):
    sock = socket.socket()
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(('0.0.0.0', port))
        return sock
    except OSError:
        sock.close()
        raise


def migrate():
    logging.info('مرحله migration: شروع ارتقای پایگاه داده')
    from alembic.config import Config
    from alembic import command
    config = Config(str(ROOT / 'backend' / 'alembic.ini'))
    config.set_main_option('script_location', str(ROOT / 'backend' / 'migrations'))
    command.upgrade(config, 'head')
    logging.info('مرحله migration: پایان موفق')


def needs_admin():
    from app.db import Session
    from app.models import User
    from sqlalchemy import select
    with Session() as session:
        return session.scalar(select(User.id).where(User.role == 'admin')) is None


def create_admin(username, password):
    from app.db import Session
    from app.models import User
    from app.main import password_hash
    from sqlalchemy import select
    username = username.strip()
    if not username or len(username) > 100 or len(password) < 10:
        raise ValueError('نام کاربری لازم است و رمز باید حداقل ۱۰ نویسه باشد')
    with Session.begin() as session:
        if session.scalar(select(User.id).where(User.role == 'admin')) is not None:
            raise ValueError('مدیر قبلاً ساخته شده است')
        if session.scalar(select(User.id).where(User.username == username)) is not None:
            raise ValueError('این نام کاربری قبلاً استفاده شده است')
        session.add(User(username=username, password=password_hash(password), role='admin'))
    logging.info('مرحله مدیر: حساب اولیه با موفقیت ساخته شد')


def application():
    from fastapi import FastAPI
    from fastapi.staticfiles import StaticFiles
    from fastapi.responses import FileResponse
    from app.main import app as api
    app = FastAPI()
    @app.get('/launcher-health')
    def health():
        return {'status': 'ready'}
    app.mount('/api', api)
    static = ROOT / 'frontend' / 'dist'
    app.mount('/assets', StaticFiles(directory=static / 'assets'), name='assets')
    @app.get('/{path:path}')
    def index(path: str):
        return FileResponse(static / 'index.html')
    return app


class Launcher:
    def __init__(self):
        self.events = queue.Queue()
        self.server = None
        self.sock = None
        self.closing = False
        self.maintenance = False
        self.applying_update = False
        self.stage = 'شروع برنامه'
        self.stage_started = time.monotonic()
        self.last_heartbeat = self.stage_started
        self.root = tk.Tk()
        self.root.title('کارگاه | مدیریت قطعات و BOM')
        self.root.geometry('800x900')
        self.root.minsize(720, 680)
        self.root.configure(bg='#101b30')
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TProgressbar', troughcolor='#243550', background='#34d6ae')
        self.frame = tk.Frame(self.root, bg='#101b30', padx=36, pady=25)
        self.frame.pack(fill='both', expand=True)
        self.label('کارگاه', 30, '#34d6ae').pack(anchor='e')
        self.label('مدیریت قطعات، سفارش و BOM', 14).pack(anchor='e', pady=(0, 25))
        self.status = self.label('آماده‌سازی پایگاه داده…', 17)
        self.status.pack(anchor='e', pady=8)
        self.progress = ttk.Progressbar(self.frame, mode='indeterminate')
        self.progress.pack(fill='x', pady=10)
        self.progress.start()
        self.body = tk.Frame(self.frame, bg='#101b30')
        self.body.pack(fill='both', expand=True)
        self.detail = self.label('', 10, '#9eafc9')
        self.detail.pack(anchor='e')
        self.button('باز کردن فایل لاگ', lambda: os.startfile(DATA / 'launcher.log'), self.frame).pack(anchor='e', pady=4)
        actions = tk.Frame(self.frame, bg='#101b30')
        actions.pack(fill='x')
        self.backup_button = self.button('بکاپ کامل', lambda: self.maintain(False), actions)
        self.backup_button.pack(side='right', padx=4)
        self.update_button = self.button('بررسی و نصب نسخه جدید', lambda: self.maintain(True), actions)
        self.update_button.pack(side='right', padx=4)
        self.label('نسخه ' + VERSION, 9, parent=actions).pack(side='left')
        self.label('با بستن این پنجره سرویس متوقف می‌شود', 10, '#9eafc9').pack(side='bottom', anchor='e')
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.root.after(100, self.poll)
        threading.Thread(target=self.prepare, daemon=True).start()

    def label(self, text, size=12, color='#edf3ff', parent=None):
        return tk.Label(parent or self.frame, text=text, font=('Segoe UI', size), bg='#101b30', fg=color, anchor='e')

    def button(self, text, command, parent=None):
        return tk.Button(parent or self.body, text=text, command=command, font=('Segoe UI', 11), bg='#34d6ae', fg='#101b30', relief='flat', padx=18, pady=7)

    def prepare(self):
        try:
            self.step('خواندن تنظیمات پورت')
            self.port = configured_port()
            logging.info('تنظیمات: port=%s; config=%s; data=%s', self.port, CONFIG_PATH, DATA)
            if not SETTINGS_PATH.exists():
                self.events.put(('locations', None))
                self.step('منتظر انتخاب محل پایدار داده‌ها')
                return
            locations = json.loads(SETTINGS_PATH.read_text(encoding='utf-8'))
            database = apply_locations(locations)
            if database.exists():
                self.step('بکاپ کامل دیتابیس و مدیا پیش از ارتقا')
                full_backup(locations, DATA / 'backups', CONFIG_PATH, SETTINGS_PATH)
            self.step('ارتقای پایگاه داده')
            migrate()
            save_locations(locations['database'], locations['media'], initialized=True)
            self.step('بررسی مدیر اولیه')
            missing = needs_admin()
            self.step('منتظر ساخت مدیر اولیه' if missing else 'مدیر موجود است؛ شروع سرویس')
            self.events.put(('admin' if missing else 'start', None))
        except Exception as exc:
            logging.exception('Preparation failed')
            self.events.put(('error', f'آماده‌سازی ناموفق: {exc}'))

    def step(self, text):
        logging.info('مرحله: %s', text)
        self.events.put(('stage', text))

    def locations_form(self):
        self.progress.stop()
        self.status.config(text='محل دائمی دیتابیس و فایل‌ها')
        self.label('این انتخاب ذخیره می‌شود؛ اجراهای بعدی همان داده‌ها را باز می‌کنند', 10, parent=self.body).pack(anchor='e')
        fields = []
        for title, default, is_file in [('فایل دیتابیس (موجود یا جدید)', DATA / 'bom.db', True), ('پوشه فایل‌ها و مدیا', DATA / 'storage', False)]:
            self.label(title, parent=self.body).pack(anchor='e', pady=(10, 0))
            row = tk.Frame(self.body, bg='#101b30')
            row.pack(fill='x', pady=4)
            field = tk.Entry(row, font=('Segoe UI', 11))
            field.insert(0, str(default))
            field.pack(side='left', fill='x', expand=True, ipady=8)
            def browse(entry=field, file=is_file):
                selected = (filedialog.asksaveasfilename(title='انتخاب دیتابیس موجود یا جدید', defaultextension='.db', confirmoverwrite=False) if file else filedialog.askdirectory())
                if selected:
                    entry.delete(0, 'end')
                    entry.insert(0, selected)
            self.button('انتخاب', browse, row).pack(side='right')
            fields.append(field)
        self.label('برای داده قبلی، دیتابیس و پوشه مدیای مربوط به همان نسخه را انتخاب کنید', 10, '#9eafc9', self.body).pack(anchor='e', pady=10)
        def submit():
            try:
                save_locations(fields[0].get(), fields[1].get())
                for child in self.body.winfo_children():
                    child.destroy()
                self.progress.start()
                threading.Thread(target=self.prepare, daemon=True).start()
            except Exception as exc:
                messagebox.showerror('محل ذخیره داده‌ها', str(exc))
        self.button('ذخیره مسیرها و ادامه', submit).pack(anchor='e', pady=10)

    def admin_form(self):
        self.progress.stop()
        self.status.config(text='ساخت مدیر اصلی')
        self.label('اطلاعات فقط در همین رایانه پردازش می‌شود', parent=self.body).pack(anchor='e')
        fields = []
        for title, secret in [('نام کاربری', False), ('رمز عبور (حداقل ۱۰ نویسه)', True), ('تکرار رمز عبور', True)]:
            self.label(title, parent=self.body).pack(anchor='e', pady=(9, 0))
            entry = tk.Entry(self.body, font=('Segoe UI', 13), show='●' if secret else '', justify='right')
            entry.pack(fill='x', pady=3)
            fields.append(entry)
        def submit():
            try:
                if fields[1].get() != fields[2].get():
                    raise ValueError('تکرار رمز یکسان نیست')
                create_admin(fields[0].get(), fields[1].get())
                for field in fields:
                    field.delete(0, 'end')
                self.start()
            except ValueError as exc:
                messagebox.showerror('اطلاعات مدیر', str(exc))
            except Exception:
                logging.exception('Admin initialization failed')
                messagebox.showerror('خطا', 'ساخت مدیر ناموفق بود؛ گزارش را بررسی کنید')
        self.button('ساخت مدیر و اجرای کارگاه', submit).pack(anchor='e', pady=15)

    def start(self):
        for child in self.body.winfo_children():
            child.destroy()
        self.status.config(text='در حال شروع سرویس…')
        self.progress.start()
        def serve():
            try:
                import uvicorn
                self.step(f'رزرو پورت ثابت {self.port}')
                self.sock = bind_server(self.port)
                self.step('بارگذاری برنامه و شروع وب‌سرور')
                self.server = uvicorn.Server(uvicorn.Config(application(), host='0.0.0.0', port=self.port, proxy_headers=False, log_config=None, access_log=False))
                thread = threading.Thread(target=self.server.run, kwargs={'sockets': [self.sock]}, daemon=True)
                thread.start()
                for _ in range(300):
                    if self.closing:
                        return
                    if self.server.started:
                        self.step(f'سرویس آماده است؛ پورت {self.port}')
                        self.events.put(('ready', None))
                        thread.join()
                        self.server = None
                        if not self.closing and not self.maintenance:
                            self.events.put(('error', 'سرویس متوقف شد؛ گزارش را بررسی کنید'))
                        return
                    if not thread.is_alive():
                        raise RuntimeError('Server exited')
                    time.sleep(.1)
                raise TimeoutError('Server startup timeout')
            except Exception:
                logging.exception('Server failed')
                if self.sock:
                    self.sock.close()
                self.server = None
                self.events.put(('error', f'اجرای پورت {self.port} ناموفق بود؛ احتمال اشغال پورت؛ فایل لاگ را بررسی کنید'))
        threading.Thread(target=serve, daemon=True).start()

    def ready(self):
        self.progress.stop()
        self.progress.config(mode='determinate', value=100)
        self.status.config(text='● کارگاه در حال اجراست', fg='#34d6ae')
        urls = [('همین رایانه', f'http://127.0.0.1:{self.port}')]
        addresses = set()
        try:
            addresses.update(socket.gethostbyname_ex(socket.gethostname())[2])
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.connect(('192.0.2.1', 80))
                addresses.add(probe.getsockname()[0])
        except OSError:
            pass
        urls += [('شبکه محلی', f'http://{ip}:{self.port}') for ip in sorted(addresses) if not ip.startswith(('127.', '169.254.'))]
        for title, url in urls:
            self.label(title, parent=self.body).pack(anchor='e', pady=(10, 0))
            row = tk.Frame(self.body, bg='#101b30')
            row.pack(fill='x', pady=5)
            entry = tk.Entry(row, font=('Consolas', 12), readonlybackground='#243550', fg='#edf3ff')
            entry.insert(0, url)
            entry.config(state='readonly')
            entry.pack(side='left', fill='x', expand=True, ipady=9)
            self.button('باز کردن', lambda u=url: webbrowser.open(u), row).pack(side='right', padx=4)
            self.button('کپی', lambda u=url: self.copy(u), row).pack(side='right', padx=4)
        self.label('دسترسی شبکه به اجازه Windows Firewall و اتصال یکسان نیاز دارد', 10, '#9eafc9', self.body).pack(anchor='e', pady=15)
        self.button('پوشه داده‌ها و گزارش', lambda: os.startfile(DATA)).pack(anchor='e')
        self.label('دیتابیس: ' + os.environ['DATABASE_URL'].removeprefix('sqlite:///'), 9, '#9eafc9', self.body).pack(anchor='e')
        self.label('فایل‌ها: ' + os.environ['STORAGE_PATH'], 9, '#9eafc9', self.body).pack(anchor='e')

    def copy(self, value):
        self.root.clipboard_clear()
        self.root.clipboard_append(value)

    def maintain(self, update):
        if self.maintenance or not self.server or not self.server.started:
            messagebox.showinfo('نگهداری', 'ابتدا منتظر آماده‌شدن سرویس بمانید')
            return
        if update and not getattr(sys, 'frozen', False):
            messagebox.showinfo('به‌روزرسانی', 'به‌روزرسانی خودکار فقط در نسخه EXE فعال است')
            return
        self.maintenance = True
        self.backup_button.config(state='disabled')
        self.update_button.config(state='disabled')
        def work():
            stopped = False
            replacing = False
            try:
                staged = None
                if update:
                    self.step('بررسی نسخه جدید از GitHub')
                    manifest = read_manifest()
                    if version_tuple(manifest['version']) <= version_tuple(VERSION):
                        self.events.put(('notice', 'آخرین نسخه نصب است'))
                        return
                    self.step('دریافت و بررسی صحت نسخه جدید')
                    staged = download_update(manifest, DATA / 'updates')
                self.step('توقف سرویس برای بکاپ سازگار')
                self.server.should_exit = True
                for _ in range(600):
                    if self.server is None:
                        break
                    time.sleep(.1)
                else:
                    raise TimeoutError('Server did not stop; backup cancelled')
                stopped = True
                self.step('بکاپ کامل دیتابیس، مدیا و تنظیمات')
                locations = json.loads(SETTINGS_PATH.read_text(encoding='utf-8'))
                backup = full_backup(locations, DATA / 'backups', CONFIG_PATH, SETTINGS_PATH)
                if update:
                    self.step('اعمال به‌روزرسانی؛ برنامه دوباره باز می‌شود')
                    schedule_replacement(sys.executable, staged, os.getpid(), DATA)
                    replacing = True
                    self.events.put(('exit-update', None))
                else:
                    self.events.put(('notice', 'بکاپ کامل ساخته شد: ' + str(backup)))
            except Exception as exc:
                logging.exception('Maintenance failed')
                self.events.put(('notice', 'عملیات انجام نشد؛ نسخه فعلی و داده‌ها حفظ شدند: ' + str(exc)))
            finally:
                if not replacing:
                    self.events.put(('maintenance-done', stopped))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        try:
            while True:
                kind, detail = self.events.get_nowait()
                if kind == 'stage':
                    self.stage = detail
                    self.stage_started = time.monotonic()
                    self.detail.config(text=detail)
                elif kind == 'admin': self.admin_form()
                elif kind == 'locations': self.locations_form()
                elif kind == 'start': self.start()
                elif kind == 'ready': self.ready()
                elif kind == 'notice': messagebox.showinfo('نگهداری کارگاه', detail)
                elif kind == 'exit-update':
                    self.applying_update = True
                    self.close()
                elif kind == 'maintenance-done':
                    self.maintenance = False
                    self.backup_button.config(state='normal')
                    self.update_button.config(state='normal')
                    if detail:
                        self.start()
                elif kind == 'error':
                    self.progress.stop()
                    self.status.config(text=detail, fg='#ff8f9c')
                    self.button('مشاهده گزارش', lambda: os.startfile(DATA)).pack(anchor='e', pady=10)
        except queue.Empty:
            pass
        elapsed = int(time.monotonic() - self.stage_started)
        self.detail.config(text=f'{self.stage} | {elapsed} ثانیه')
        if time.monotonic() - self.last_heartbeat >= 10:
            logging.info('وضعیت: %s | elapsed=%ss', self.stage, elapsed)
            self.last_heartbeat = time.monotonic()
        if not self.closing:
            self.root.after(100, self.poll)

    def close(self):
        if self.maintenance and not self.applying_update:
            messagebox.showinfo('نگهداری', 'عملیات نگهداری در جریان است؛ منتظر پایان آن بمانید')
            return
        logging.info('توقف: درخواست بستن پنجره و خاموش‌کردن سرویس')
        self.closing = True
        if self.server:
            self.server.should_exit = True
        self.root.after(100, self.finish_close)

    def finish_close(self):
        if self.server and self.server.started:
            self.root.after(100, self.finish_close)
        else:
            self.root.destroy()


def main():
    # Hold the handle for the entire process; prevent competing migrations/servers.
    ctypes.windll.kernel32.CreateMutexW.restype = ctypes.c_void_p
    ctypes.windll.kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, 'Local\\BoMDesktopLauncher')
    if ctypes.windll.kernel32.GetLastError() == 183:
        ctypes.windll.user32.MessageBoxW(None, 'کارگاه قبلاً باز شده است', 'کارگاه', 0)
        return
    handler = RotatingFileHandler(DATA / 'launcher.log', maxBytes=2_000_000, backupCount=2, encoding='utf-8')
    logging.basicConfig(level=logging.INFO, handlers=[handler], format='%(asctime)s %(levelname)s [%(threadName)s] %(name)s: %(message)s')
    logging.info('========== شروع لانچر ==========')
    threading.excepthook = lambda args: logging.error('Unhandled worker failure', exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
    try:
        launcher = Launcher()
        launcher.root.report_callback_exception = lambda *exc: logging.error('UI callback failed', exc_info=exc)
        launcher.root.mainloop()
        logging.info('توقف کامل لانچر')
    except Exception:
        logging.exception('Launcher startup failed')
        ctypes.windll.user32.MessageBoxW(None, f'خطای راه‌اندازی؛ گزارش: {DATA / "launcher.log"}', 'کارگاه', 0)
    finally:
        ctypes.windll.kernel32.CloseHandle(mutex)


if __name__ == '__main__':
    main()


