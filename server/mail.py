"""Send login codes: Azure Communication Services email first, Gmail SMTP when Azure is rate limited.

Settings come from the environment (the server's env file); none are stored in the code:
  MAIL_MODE=azure  ACS_ENDPOINT, ACS_ACCESS_KEY, ACS_SENDER, and for the fallback
                   SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM
  MAIL_MODE=smtp   SMTP_* only
The Azure-managed sender allows only a few emails a minute and an hour. When Azure answers
429 (rate limit), 5xx, or cannot be reached, the code goes out through Gmail instead.
Other Azure answers (for example a wrong key) are configuration errors and are not hidden.
"""
import base64
import hashlib
import hmac
import json
import logging
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage
from email.utils import formatdate
from urllib.parse import urlsplit

ACS_API_VERSION = '2023-03-31'
SUBJECT = '同频 Campus 登录验证码'
log = logging.getLogger('campus.mail')


class MailError(Exception):
    """Sending failed; the message is safe to log (no addresses, codes or keys)."""


class AzureUnavailable(MailError):
    """Azure refused for rate limit, failed on its side, or could not be reached: use the fallback."""


def body_text(code):
    return f'你的验证码是 {code}，10 分钟内有效。未请求请忽略。\nYour SameWave Campus code is {code}. It expires in 10 minutes.'


def acs_request(endpoint, access_key, sender, recipient, code, date=None):
    """Build the signed ACS email request (HMAC-SHA256, as documented for Communication Services)."""
    parts = urlsplit(endpoint)
    if parts.scheme != 'https' or not parts.hostname:
        raise MailError('ACS_ENDPOINT must be an https address')
    path_and_query = f'/emails:send?api-version={ACS_API_VERSION}'
    body = json.dumps({
        'senderAddress': sender,
        'recipients': {'to': [{'address': recipient}]},
        'content': {'subject': SUBJECT, 'plainText': body_text(code)},
    }, ensure_ascii=False).encode()
    date = date or formatdate(usegmt=True)
    content_hash = base64.b64encode(hashlib.sha256(body).digest()).decode()
    to_sign = f'POST\n{path_and_query}\n{date};{parts.netloc};{content_hash}'
    signature = base64.b64encode(hmac.new(base64.b64decode(access_key), to_sign.encode(), hashlib.sha256).digest()).decode()
    headers = {
        'Content-Type': 'application/json',
        'x-ms-date': date,
        'x-ms-content-sha256': content_hash,
        'Authorization': f'HMAC-SHA256 SignedHeaders=x-ms-date;host;x-ms-content-sha256&Signature={signature}',
    }
    return urllib.request.Request(f'https://{parts.netloc}{path_and_query}', data=body, headers=headers, method='POST')


def send_azure(env, recipient, code, opener=urllib.request.urlopen):
    try:
        request = acs_request(env['ACS_ENDPOINT'], env['ACS_ACCESS_KEY'], env['ACS_SENDER'], recipient, code)
    except KeyError as missing:
        raise MailError(f'missing setting {missing.args[0]}') from None
    try:
        with opener(request, timeout=10) as response:
            if response.status != 202:
                raise MailError(f'Azure email answered {response.status}')
    except urllib.error.HTTPError as exc:
        if exc.code == 429 or exc.code >= 500:
            raise AzureUnavailable(f'Azure email answered {exc.code}') from None
        raise MailError(f'Azure email answered {exc.code}') from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AzureUnavailable(f'Azure email unreachable: {type(exc).__name__}') from None


def send_smtp(env, recipient, code, smtp_factory=smtplib.SMTP):
    try:
        host, sender = env['SMTP_HOST'], env['SMTP_FROM']
    except KeyError as missing:
        raise MailError(f'missing setting {missing.args[0]}') from None
    msg = EmailMessage()
    msg['From'], msg['To'], msg['Subject'] = sender, recipient, SUBJECT
    msg.set_content(body_text(code))
    try:
        with smtp_factory(host, int(env.get('SMTP_PORT', '587')), timeout=10) as smtp:
            smtp.starttls()
            if env.get('SMTP_USER'):
                smtp.login(env['SMTP_USER'], env['SMTP_PASSWORD'])
            smtp.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError(f'SMTP failed: {type(exc).__name__}') from None


def send_code(mode, env, recipient, code, opener=urllib.request.urlopen, smtp_factory=smtplib.SMTP):
    """Send one login code. Returns 'azure' or 'smtp' (which one delivered); raises MailError."""
    if mode == 'smtp':
        send_smtp(env, recipient, code, smtp_factory)
        return 'smtp'
    if mode != 'azure':
        raise MailError(f'unknown MAIL_MODE {mode!r}')
    try:
        send_azure(env, recipient, code, opener)
        return 'azure'
    except AzureUnavailable as exc:
        if not env.get('SMTP_HOST'):
            raise
        log.warning('%s; sending through the Gmail fallback', exc)
    send_smtp(env, recipient, code, smtp_factory)
    return 'smtp'
