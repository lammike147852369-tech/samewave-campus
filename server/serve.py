"""Same-origin HTTP adapter. Deploy behind TLS reverse proxy; do not expose local dev mail."""
import argparse
import json
import os
import sys
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from core import Campus, Error, MAX_BYTES, ROOT, packed, uid


def make_handler(app, origin):
    class Handler(BaseHTTPRequestHandler):
        server_version = 'Campus'

        def log_message(self, *_):
            # Deliberately omit URLs, request bodies, identifiers and cookies.
            pass

        def send(self, status, content, mime='application/json; charset=utf-8', cookie=None):
            if isinstance(content, dict):
                content = packed({**content, 'request_id': self.request_id}).encode()
            self.send_response(status)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(content)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('X-Frame-Options', 'DENY')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            if cookie:
                self.send_header('Set-Cookie', cookie)
            self.end_headers()
            self.wfile.write(content)

        def handle_request(self):
            self.request_id = uid()
            try:
                url = urlsplit(self.path)
                path = unquote(url.path)
                if path == '/health' and self.command == 'GET':
                    return self.send(200, {'ok': True})
                if not path.startswith('/api/v1/'):
                    if self.command != 'GET':
                        raise Error(405, '此地址只支持读取。')
                    base = ROOT / ('dist' if path.startswith('/demo/') else 'account')
                    relative = path[len('/demo/'):] if path.startswith('/demo/') else path.lstrip('/')
                    target = (base / (relative or 'index.html')).resolve()
                    if not target.is_relative_to(base.resolve()) or not target.is_file():
                        raise Error(404, '页面不存在。')
                    mime = {'.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8'}.get(target.suffix)
                    if not mime:
                        raise Error(404, '页面不存在。')
                    return self.send(200, target.read_bytes(), mime)
                if self.command not in ('GET', 'HEAD'):
                    # Require same-origin browser writes even before a session exists.
                    if self.headers.get('Origin') != origin or self.headers.get('Sec-Fetch-Site') == 'cross-site':
                        raise Error(403, '仅接受来自本站的请求。')
                cookies = SimpleCookie()
                try:
                    cookies.load(self.headers.get('Cookie', ''))
                except Exception:
                    raise Error(400, 'Cookie 无效。') from None
                token = cookies['campus_session'].value if 'campus_session' in cookies else ''
                route = path[len('/api/v1'):]
                if self.command == 'GET':
                    payload = {k: v[-1] for k, v in parse_qs(url.query).items()}
                else:
                    if self.headers.get('Transfer-Encoding'):
                        raise Error(400, '不支持此传输格式。')
                    try:
                        size = int(self.headers.get('Content-Length', '0'))
                    except ValueError:
                        raise Error(400, '请求长度无效。') from None
                    image = route.startswith('/media/') and route.endswith('/complete')
                    if not 0 <= size <= (MAX_BYTES if image else 65536):
                        raise Error(413, '请求内容超过大小限制。')
                    raw = self.rfile.read(size)
                    if image:
                        payload = {'_raw': raw}
                    else:
                        if size and self.headers.get_content_type() != 'application/json':
                            raise Error(415, '请使用 JSON 请求。')
                        try:
                            payload = json.loads(raw or b'{}')
                        except (ValueError, UnicodeDecodeError):
                            raise Error(400, 'JSON 格式无效。') from None
                        if not isinstance(payload, dict):
                            raise Error(400, '请求应为 JSON 对象。')
                response = app.dispatch(self.command, route, payload, token, self.headers.get('X-CSRF-Token', ''), self.client_address[0])
                cookie = None
                secure = '; Secure' if not app.dev else ''
                if '_session' in response:
                    cookie = f"campus_session={response.pop('_session')}; Path=/; HttpOnly; SameSite=Strict; Max-Age=604800{secure}"
                if response.pop('_clear_session', False):
                    cookie = f'campus_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0{secure}'
                if '_image' in response:
                    return self.send(200, response['_image'], 'image/jpeg')
                return self.send(200, response, cookie=cookie)
            except Error as exc:
                self.send(exc.status, {'error': exc.message})
            except Exception as exc:
                # Log type only: DB exception text may contain private values.
                print(packed({'request_id': self.request_id, 'error_type': type(exc).__name__}), file=sys.stderr)
                self.send(500, {'error': '服务暂时无法处理请求，请稍后重试。'})

        do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = handle_request

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=5173)
    args = parser.parse_args()
    os.umask(0o077)
    app = Campus(ROOT / '.runtime')
    origin = os.environ.get('APP_ORIGIN', f'http://127.0.0.1:{args.port}')
    if not app.dev and not origin.startswith('https://'):
        raise RuntimeError('Production APP_ORIGIN must use HTTPS')
    server = ThreadingHTTPServer(('127.0.0.1', args.port), make_handler(app, origin))
    print(f'Local: http://127.0.0.1:{args.port}', flush=True)
    print('P0 development environment. Campus verification is manual; publication requires policy configuration.', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
