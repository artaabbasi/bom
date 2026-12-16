import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from launcher.maintenance import full_backup, download_update, BINARY_URL, version_tuple

class MaintenanceTests(unittest.TestCase):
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

if __name__=='__main__': unittest.main()
