import os
import tempfile
import unittest
from pathlib import Path
os.environ['BOM_DATA_DIR'] = tempfile.mkdtemp(prefix='bom-launcher-test-')
from launcher.main import migrate, needs_admin, create_admin, application, DATA, configured_port, bind_server
from fastapi.testclient import TestClient

class LauncherTests(unittest.TestCase):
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
