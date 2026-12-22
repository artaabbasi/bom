"""Offline snapshots and explicit, checksum-verified Windows self-update."""
import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from contextlib import closing
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

VERSION = '1.2.2'
MANIFEST_URL = 'https://raw.githubusercontent.com/artaabbasi/bom/refs/heads/main/launcher-release.json'
BINARY_URL = 'https://raw.githubusercontent.com/artaabbasi/bom/refs/heads/main/BoM.exe'


def full_backup(locations, destination, config=None, settings=None):
    """Caller must stop the service before taking this snapshot."""
    database, media = Path(locations['database']), Path(locations['media'])
    if not database.is_file() or not media.is_dir():
        raise ValueError('دیتابیس یا پوشه مدیا در دسترس نیست؛ بکاپ کامل ساخته نشد')
    if media.is_symlink() or media.is_junction():
        raise ValueError('پوشه مدیا باید مسیر واقعی باشد، نه لینک')
    destination = Path(destination)
    if destination == media or media in destination.parents:
        raise ValueError('پوشه بکاپ باید خارج از پوشه مدیا باشد')
    destination.mkdir(parents=True, exist_ok=True)
    final = destination / (datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '-full.zip')
    partial = final.with_suffix('.partial')
    try:
        with tempfile.TemporaryDirectory() as work:
            snapshot = Path(work) / 'bom.db'
            with closing(sqlite3.connect(database)) as source, closing(sqlite3.connect(snapshot)) as target:
                source.backup(target)
                if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise RuntimeError('Database integrity check failed')
            with zipfile.ZipFile(partial, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr('media/', '')
                archive.write(snapshot, 'database/bom.db')
                archive.writestr('locations.json', json.dumps(locations, ensure_ascii=False, indent=2))
                for name, path in [('launcher.ini', config), ('saved-locations.json', settings)]:
                    if path and Path(path).exists():
                        archive.write(path, name)
                for path in media.rglob('*'):
                    if path.is_symlink() or path.is_junction():
                        raise ValueError('مدیا دارای لینک یا junction است؛ برای بکاپ کامل مسیر واقعی را استفاده کنید')
                    if path.is_file():
                        archive.write(path, 'media/' + path.relative_to(media).as_posix())
                archive.writestr('RESTORE.txt', 'Stop BoM. Extract database/bom.db and media/ together. Select their absolute paths in locations.json in the BoM user data folder. Preserve launcher.ini. Never restore while server is running.\n')
            with zipfile.ZipFile(partial) as archive:
                if archive.testzip() is not None:
                    raise RuntimeError('Backup archive verification failed')
            os.replace(partial, final)
    except Exception:
        partial.unlink(missing_ok=True)
        raise
    logging.info('بکاپ کامل تأیید شد: %s (%s bytes)', final, final.stat().st_size)
    return final


def version_tuple(value):
    parts = value.split('.')
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError('Invalid update version')
    return tuple(map(int, parts))


def read_manifest():
    with urllib.request.urlopen(MANIFEST_URL, timeout=20) as response:
        data = response.read(65537)
    if len(data) > 65536:
        raise ValueError('Update manifest too large')
    value = json.loads(data)
    version_tuple(value['version'])
    if value['url'] != BINARY_URL or len(value['sha256']) != 64:
        raise ValueError('Invalid update source or checksum')
    return value


def download_update(manifest, directory):
    if manifest['url'] != BINARY_URL:
        raise ValueError('Untrusted update source')
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / 'BoM.next.exe'
    digest = hashlib.sha256()
    try:
        with urllib.request.urlopen(BINARY_URL, timeout=30) as response:
            length = int(getattr(response, 'headers', {}).get('Content-Length', '0'))
            ranged = getattr(response, 'headers', {}).get('Accept-Ranges') == 'bytes' and length > 1024 * 1024
            if length > 150 * 1024 * 1024:
                raise ValueError('Update exceeds size limit')
            if not ranged:
                with target.open('wb') as output:
                    total = 0
                    while chunk := response.read(64 * 1024):
                        total += len(chunk)
                        if total > 150 * 1024 * 1024:
                            raise ValueError('Update exceeds size limit')
                        output.write(chunk)
                        digest.update(chunk)
                        logging.info('دریافت آپدیت: %s bytes', total)
        if ranged:
            with tempfile.TemporaryDirectory(dir=directory) as work:
                ranges = [(start, min(start + 1024 * 1024, length) - 1) for start in range(0, length, 1024 * 1024)]
                def fetch(bounds):
                    start, end = bounds
                    request = urllib.request.Request(BINARY_URL, headers={'Range': f'bytes={start}-{end}'})
                    piece = Path(work) / str(start)
                    deadline = time.monotonic() + 180
                    with urllib.request.urlopen(request, timeout=30) as response, piece.open('wb') as output:
                        if response.status != 206 or response.headers.get('Content-Range') != f'bytes {start}-{end}/{length}':
                            raise ValueError('Server returned invalid download range')
                        size = 0
                        while chunk := response.read(64 * 1024):
                            size += len(chunk)
                            if size > end - start + 1 or time.monotonic() > deadline:
                                raise TimeoutError('Update range too large or too slow')
                            output.write(chunk)
                        if size != end - start + 1:
                            raise ValueError('Incomplete update range')
                    return size
                with ThreadPoolExecutor(max_workers=12) as executor:
                    futures = [executor.submit(fetch, bounds) for bounds in ranges]
                    total = 0
                    for future in as_completed(futures):
                        total += future.result()
                        logging.info('دریافت آپدیت: %s / %s bytes', total, length)
                with target.open('wb') as output:
                    for start, _ in ranges:
                        with (Path(work) / str(start)).open('rb') as piece:
                            while chunk := piece.read(256 * 1024):
                                output.write(chunk)
                                digest.update(chunk)
        if digest.hexdigest().lower() != manifest['sha256'].lower():
            raise ValueError('Update checksum mismatch')
        with target.open('rb') as binary:
            if binary.read(2) != b'MZ':
                raise ValueError('Invalid Windows executable')
        return target
    except Exception:
        target.unlink(missing_ok=True)
        raise


def schedule_replacement(target, staged, pid, log_dir):
    target, staged, log_dir = Path(target), Path(staged), Path(log_dir)
    def literal(path):
        return "'" + str(path).replace("'", "''") + "'"
    script = log_dir / 'apply-update.ps1'
    script.write_text("$ErrorActionPreference = 'Stop'\n" +
        f'$target = {literal(target)}\n$staged = {literal(staged)}\n$log = {literal(log_dir / "updater.log")}\n' +
        f'Wait-Process -Id {int(pid)} -ErrorAction SilentlyContinue\n' + r'''
$previous = $target + '.previous'
$applied = $false
try {
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        try {
            Copy-Item -LiteralPath $target -Destination $previous -Force
            Move-Item -LiteralPath $staged -Destination $target -Force
            $applied = $true
            break
        } catch { Start-Sleep -Seconds 1 }
    }
    if (-not $applied) { throw 'Replacement failed after 60 retries; original executable retained' }
    Start-Process -FilePath $target -WorkingDirectory ([System.IO.Path]::GetDirectoryName($target)) -WindowStyle Hidden
    Add-Content -LiteralPath $log -Value "$(Get-Date -Format o) Update applied; previous executable retained"
} catch {
    Add-Content -LiteralPath $log -Value "$(Get-Date -Format o) Update failed: $_"
    if ($applied) { Copy-Item -LiteralPath $previous -Destination $target -Force }
}
''', encoding='utf-8-sig')
    # A onefile child inherits PyInstaller's temporary runtime. The old runtime
    # is deleted at exit; a restarted executable must unpack a fresh runtime.
    environment = {key: value for key, value in os.environ.items()
                   if not key.startswith('_PYI_') and key != '_MEIPASS2'}
    environment['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    subprocess.Popen(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script)],
                     creationflags=subprocess.CREATE_NO_WINDOW, env=environment)
