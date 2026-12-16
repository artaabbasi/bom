import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sqlite3
os.environ['BOM_DATA_DIR'] = tempfile.mkdtemp(prefix='bom-launcher-test-')
from launcher.main import migrate, needs_admin, create_admin, application, DATA, configured_port, bind_server, save_locations, apply_locations, backup_database
from fastapi.testclient import TestClient

class LauncherTests(unittest.TestCase):
    def test_persistent_locations_and_missing_data_guard(self):
        folder = Path(tempfile.mkdtemp())
        database, media = folder / 'chosen.db', folder / 'media'
        settings = folder / 'locations.json'
        value = save_locations(database, media, path=settings)
        with patch.dict(os.environ):
            apply_locations(value)
            with sqlite3.connect(database) as db:
                db.execute('create table preserved(value text)')
                db.execute("insert into preserved values ('keep-me')")
            db.close()
            (media / 'document.txt').write_text('keep-file')
            value = save_locations(database, media, initialized=True, path=settings)
            for _ in range(2):
                apply_locations(value)
                backup_database(database)
            with sqlite3.connect(database) as db:
                self.assertEqual(db.execute('select value from preserved').fetchone()[0], 'keep-me')
            db.close()
            self.assertEqual((media / 'document.txt').read_text(), 'keep-file')
            database.rename(folder / 'moved.db')
            with self.assertRaises(ValueError):
                apply_locations(value)
            self.assertFalse(database.exists())

    def test_fixed_port_and_conflict(self):
        path = DATA / 'test.ini'
        path.write_text('[server]\nport = 18372\n', encoding='utf-8')
        self.assertEqual(configured_port(path), 18372)
        self.assertEqual(configured_port(path), 18372)
        for value in ('0', '65536', 'abc'):
            path.write_text('[server]\nport = ' + value, encoding='utf-8')
            with self.assertRaises(ValueError):
                configured_port(path)
        with bind_server(0) as sock:
            with self.assertRaises(OSError):
                bind_server(sock.getsockname()[1])

    def test_first_run_and_existing_admin(self):
        migrate()
        self.assertTrue(needs_admin())
        with self.assertRaises(ValueError):
            create_admin('owner', 'short')
        create_admin('owner', 'test-only-password-123')
        self.assertFalse(needs_admin())
        with self.assertRaises(ValueError):
            create_admin('other', 'test-only-password-456')
        migrate()
        self.assertFalse(needs_admin())
        with TestClient(application()) as client:
            self.assertEqual(client.get('/launcher-health').json(), {'status': 'ready'})
            self.assertEqual(client.get('/login').status_code, 200)
            self.assertEqual(client.post('/api/auth/login', json={'username':'owner', 'password':'wrong'}).status_code, 401)
            self.assertEqual(client.post('/api/auth/login', json={'username':'owner', 'password':'test-only-password-123'}).status_code, 200)
        self.assertNotIn(b'test-only-password', (DATA / 'bom.db').read_bytes())

if __name__ == '__main__':
    unittest.main()
