import http.client
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import Campus
from serve import make_handler


class HTTPTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'APP_ENV': 'development'})
        self.env.start()
        self.codes = {}
        self.app = Campus(self.tmp.name, mailer=lambda e, c: self.codes.update({e: c}))
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(self.app, 'http://campus.test'))
        self.worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.worker.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join()
        self.env.stop()
        self.tmp.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        conn.close()
        return result

    def test_static_and_cross_origin_rejection(self):
        self.assertEqual(self.request('GET', '/')[0], 200)
        self.assertEqual(self.request('GET', '/demo/')[0], 200)
        self.assertEqual(self.request('GET', '/.runtime/dev-mailbox.json')[0], 404)
        self.assertEqual(self.request('GET', '/../server/core.py')[0], 404)
        self.assertEqual(self.request('GET', '/api/v1/me')[0], 401)
        self.assertEqual(self.request('POST', '/api/v1/auth/email-code', '{}', {'Origin': 'http://evil.test', 'Content-Type': 'application/json'})[0], 403)
        self.assertEqual(self.request('POST', '/api/v1/auth/email-code', '[]', {'Origin': 'http://campus.test', 'Content-Type': 'application/json'})[0], 400)

    def test_cookie_csrf_and_no_private_cache(self):
        import json
        headers = {'Origin': 'http://campus.test', 'Content-Type': 'application/json'}
        self.request('POST', '/api/v1/auth/email-code', '{"email":"test@example.test"}', headers)
        status, response_headers, raw = self.request('POST', '/api/v1/auth/verify', json.dumps({'email':'test@example.test','code':self.codes['test@example.test']}), headers)
        self.assertEqual(status, 200)
        cookie = response_headers['Set-Cookie']
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=Strict', cookie)
        self.assertNotIn('_session', json.loads(raw))
        csrf = json.loads(raw)['csrf']
        headers['Cookie'] = cookie.split(';')[0]
        self.assertEqual(self.request('POST', '/api/v1/auth/logout', '{}', headers)[0], 403)
        headers['X-CSRF-Token'] = csrf
        status, response_headers, _ = self.request('GET', '/api/v1/me', headers=headers)
        self.assertEqual(status, 200)
        self.assertEqual(response_headers['Cache-Control'], 'no-store')
        self.assertEqual(response_headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(self.request('POST', '/api/v1/auth/logout', '{}', headers)[0], 200)
        self.assertEqual(self.request('GET', '/api/v1/me', headers=headers)[0], 401)


if __name__ == '__main__':
    unittest.main()
