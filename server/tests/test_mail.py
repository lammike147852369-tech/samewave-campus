"""Login-code email: Azure Communication Services first, Gmail SMTP fallback on rate limit."""
import base64
import hashlib
import hmac
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mail  # noqa: E402
from core import Campus, Error  # noqa: E402

KEY = base64.b64encode(b'k' * 32).decode()
ENV = {
    'ACS_ENDPOINT': 'https://example-acs.asiapacific.communication.azure.com/',
    'ACS_ACCESS_KEY': KEY,
    'ACS_SENDER': 'DoNotReply@example.azurecomm.net',
    'SMTP_HOST': 'smtp.gmail.com', 'SMTP_PORT': '587', 'SMTP_USER': 'sender@example.com',
    'SMTP_PASSWORD': 'app-password-for-tests', 'SMTP_FROM': 'SameWave Campus <sender@example.com>',
}


class FakeResponse:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeSMTP:
    sent = []

    def __init__(self, host, port, timeout):
        self.host, self.port, self.steps = host, port, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        self.steps.append('starttls')

    def login(self, user, password):
        self.steps.append('login')

    def send_message(self, msg):
        FakeSMTP.sent.append((self.host, self.port, self.steps[:], msg))


def http_error(code):
    return urllib.error.HTTPError('https://x/emails:send', code, 'error', {}, io.BytesIO(b'{}'))


class AcsSigningTest(unittest.TestCase):
    def test_request_is_signed_as_communication_services_expects(self):
        date = 'Fri, 20 Nov 2026 06:00:00 GMT'
        req = mail.acs_request(ENV['ACS_ENDPOINT'], KEY, ENV['ACS_SENDER'], 'a@nottingham.edu.my', '123456', date=date)
        host = 'example-acs.asiapacific.communication.azure.com'
        self.assertEqual(req.full_url, f'https://{host}/emails:send?api-version=2023-03-31')
        self.assertEqual(req.get_method(), 'POST')
        body = json.loads(req.data)
        self.assertEqual(body['senderAddress'], ENV['ACS_SENDER'])
        self.assertEqual(body['recipients'], {'to': [{'address': 'a@nottingham.edu.my'}]})
        self.assertIn('123456', body['content']['plainText'])
        content_hash = base64.b64encode(hashlib.sha256(req.data).digest()).decode()
        self.assertEqual(req.get_header('X-ms-content-sha256'), content_hash)
        self.assertEqual(req.get_header('X-ms-date'), date)
        to_sign = f'POST\n/emails:send?api-version=2023-03-31\n{date};{host};{content_hash}'
        expected = base64.b64encode(hmac.new(b'k' * 32, to_sign.encode(), hashlib.sha256).digest()).decode()
        self.assertEqual(req.get_header('Authorization'),
                         f'HMAC-SHA256 SignedHeaders=x-ms-date;host;x-ms-content-sha256&Signature={expected}')

    def test_endpoint_must_be_https(self):
        with self.assertRaises(mail.MailError):
            mail.acs_request('http://x.communication.azure.com', KEY, 's@x', 'a@b.c', '000000')


class SendCodeTest(unittest.TestCase):
    def setUp(self):
        FakeSMTP.sent = []

    def test_azure_is_used_first(self):
        calls = []
        opener = lambda req, timeout: calls.append(req) or FakeResponse(202)
        self.assertEqual(mail.send_code('azure', ENV, 'a@nottingham.edu.my', '123456', opener, FakeSMTP), 'azure')
        self.assertEqual(len(calls), 1)
        self.assertEqual(FakeSMTP.sent, [])

    def test_gmail_takes_over_when_azure_is_rate_limited_or_down(self):
        for failure in (http_error(429), http_error(503), urllib.error.URLError('down'), TimeoutError()):
            FakeSMTP.sent = []
            def opener(req, timeout, failure=failure):
                raise failure
            with self.subTest(failure=type(failure).__name__), self.assertLogs('campus.mail', 'WARNING') as logs:
                self.assertEqual(mail.send_code('azure', ENV, 'a@nottingham.edu.my', '654321', opener, FakeSMTP), 'smtp')
            host, port, steps, msg = FakeSMTP.sent[0]
            self.assertEqual((host, port, steps), ('smtp.gmail.com', 587, ['starttls', 'login']))
            self.assertEqual(msg['To'], 'a@nottingham.edu.my')
            self.assertIn('654321', msg.get_content())
            log_text = ' '.join(logs.output)
            self.assertNotIn('654321', log_text)
            self.assertNotIn('a@nottingham.edu.my', log_text)

    def test_configuration_errors_are_not_hidden_by_the_fallback(self):
        def opener(req, timeout):
            raise http_error(401)
        with self.assertRaises(mail.MailError) as caught:
            mail.send_code('azure', ENV, 'a@nottingham.edu.my', '123456', opener, FakeSMTP)
        self.assertNotIsInstance(caught.exception, mail.AzureUnavailable)
        self.assertEqual(FakeSMTP.sent, [])

    def test_rate_limit_without_a_fallback_is_an_error(self):
        env = {k: v for k, v in ENV.items() if not k.startswith('SMTP_')}
        def opener(req, timeout):
            raise http_error(429)
        with self.assertRaises(mail.AzureUnavailable):
            mail.send_code('azure', env, 'a@nottingham.edu.my', '123456', opener, FakeSMTP)

    def test_missing_settings_and_unknown_modes_fail_without_secrets(self):
        with self.assertRaises(mail.MailError) as caught:
            mail.send_code('azure', {}, 'a@b.c', '123456', lambda *a, **k: FakeResponse(202), FakeSMTP)
        self.assertIn('ACS_ENDPOINT', str(caught.exception))
        with self.assertRaises(mail.MailError):
            mail.send_code('carrier-pigeon', ENV, 'a@b.c', '123456')
        for value in (KEY, ENV['SMTP_PASSWORD']):
            self.assertNotIn(value, str(caught.exception))

    def test_smtp_only_mode(self):
        self.assertEqual(mail.send_code('smtp', ENV, 'a@nottingham.edu.my', '111111', smtp_factory=FakeSMTP), 'smtp')
        self.assertEqual(len(FakeSMTP.sent), 1)


class CampusMailModeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_azure_mode_sends_through_the_mail_module(self):
        app = Campus(self.tmp.name, development=True, mail_mode='azure')
        with patch.object(mail, 'send_code') as send:
            app.send_mail('a@nottingham.edu.my', '123456')
        self.assertEqual(send.call_args.args[0], 'azure')
        self.assertEqual(send.call_args.args[2:], ('a@nottingham.edu.my', '123456'))

    def test_failed_delivery_becomes_a_503_and_the_code_is_dropped(self):
        with patch.dict(os.environ, {'MINIMUM_AGE': '18'}):
            app = Campus(self.tmp.name, development=True, mail_mode='azure', clock=lambda: 1_800_000_000)
            with patch.object(mail, 'send_code', side_effect=mail.MailError('Azure email answered 401')):
                with self.assertRaises(Error) as caught:
                    app.issue_code({'email': 'a@nottingham.edu.my'}, '203.0.113.9')
        self.assertEqual(caught.exception.status, 503)
        with app.db.transaction() as db:
            self.assertIsNone(db.execute('SELECT * FROM email_codes').fetchone())

    def test_disabled_mode_still_refuses(self):
        app = Campus(self.tmp.name, development=True, mail_mode='disabled')
        with self.assertRaises(Error) as caught:
            app.send_mail('a@nottingham.edu.my', '123456')
        self.assertEqual(caught.exception.status, 503)


if __name__ == '__main__':
    unittest.main()
