import os
import subprocess
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from launcher.maintenance import full_backup, download_update, BINARY_URL, version_tuple, schedule_replacement

class MaintenanceTests(unittest.TestCase):
    def test_restart_discards_inherited_onefile_runtime(self):
        root=Path(tempfile.mkdtemp())
        inherited={'_PYI_APPLICATION_HOME_DIR':str(root/'deleted-runtime'),
                   '_PYI_ARCHIVE_FILE':str(root/'BoM.exe'),'_PYI_PARENT_PROCESS_LEVEL':'1',
                   '_MEIPASS2':str(root/'deleted-runtime'),'BOM_DATA_DIR':str(root/'data')}
        with patch.dict(os.environ,inherited),patch('subprocess.Popen') as popen:
            schedule_replacement(root/'BoM.exe',root/'next.exe',12345,root)
        environment=popen.call_args.kwargs['env']
        self.assertEqual(environment['PYINSTALLER_RESET_ENVIRONMENT'],'1')
        self.assertEqual(environment['BOM_DATA_DIR'],inherited['BOM_DATA_DIR'])
        self.assertFalse(any(key.startswith('_PYI_') or key=='_MEIPASS2' for key in environment))
        self.assertIn('Wait-Process -Id 12345',(root/'apply-update.ps1').read_text(encoding='utf-8-sig'))

    def test_complete_backup_and_restore(self):
        root=Path(tempfile.mkdtemp())
        db=root/'source.db'; media=root/'files'; media.mkdir()
        connection=sqlite3.connect(db)
        connection.execute('create table items(value text)')
        connection.execute("insert into items values ('preserved')")
        connection.commit(); connection.close()
        (media/'nested').mkdir(); (media/'nested'/'مدرک.bin').write_bytes(b'original media')
        config=root/'launcher.ini'; config.write_text('[server]\nport=8000')
        snapshot=full_backup({'database':str(db),'media':str(media),'initialized':True}, root/'backups',config)
        restored=root/'restored'
        with zipfile.ZipFile(snapshot) as archive:
            self.assertIsNone(archive.testzip())
            archive.extractall(restored)
        connection=sqlite3.connect(restored/'database'/'bom.db')
        self.assertEqual(connection.execute('select value from items').fetchone()[0],'preserved')
        connection.close()
        self.assertEqual((restored/'media'/'nested'/'مدرک.bin').read_bytes(),b'original media')
        self.assertTrue((restored/'launcher.ini').exists())
        with self.assertRaises(ValueError):
            full_backup({'database':str(db),'media':str(media)}, media/'backups')

    def test_update_checksum_and_version(self):
        root=Path(tempfile.mkdtemp()); data=b'MZ-test-windows-binary'
        manifest={'url':BINARY_URL,'sha256':hashlib.sha256(data).hexdigest()}
        with patch('urllib.request.urlopen', return_value=io.BytesIO(data)):
            self.assertEqual(download_update(manifest,root).read_bytes(),data)
        manifest['sha256']='0'*64
        with patch('urllib.request.urlopen', return_value=io.BytesIO(data)):
            with self.assertRaises(ValueError): download_update(manifest,root)
        self.assertFalse((root/'BoM.next.exe').exists())
        self.assertGreater(version_tuple('1.10.0'),version_tuple('1.2.0'))

    def test_ranged_download_reassembles_verified_binary(self):
        root=Path(tempfile.mkdtemp()); data=b'MZ'+b'x'*(1024*1024+10)
        manifest={'url':BINARY_URL,'sha256':hashlib.sha256(data).hexdigest()}
        def response(request, **kwargs):
            if isinstance(request,str):
                result=io.BytesIO(b'')
                result.headers={'Content-Length':str(len(data)),'Accept-Ranges':'bytes'}
            else:
                start,end=map(int,request.get_header('Range').split('=')[1].split('-'))
                result=io.BytesIO(data[start:end+1]); result.status=206
                result.headers={'Content-Range':f'bytes {start}-{end}/{len(data)}'}
            return result
        with patch('urllib.request.urlopen',side_effect=response):
            self.assertEqual(download_update(manifest,root).read_bytes(),data)

if __name__=='__main__': unittest.main()
