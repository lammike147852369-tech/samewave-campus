import concurrent.futures
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import Campus, Error, MAX_BYTES
from PIL import Image


class CampusTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'APP_ENV': 'development', 'MINIMUM_AGE': '18', 'VERIFICATION_POLICY': 'TEST_ONLY_MANUAL_REVIEW'})
        self.env.start()
        self.codes = {}
        self.now = 1_800_000_000
        self.app = Campus(self.tmp.name, mailer=lambda email, code: self.codes.update({email: code}), clock=lambda: self.now)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def account(self, name):
        email = name + '@example.test'
        self.app.dispatch('POST', '/auth/email-code', {'email': email}, ip=name)
        login = self.app.dispatch('POST', '/auth/verify', {'email': email, 'code': self.codes[email]}, ip=name)
        token, csrf = login['_session'], login['csrf']
        me = self.app.dispatch('GET', '/me', token=token)
        return {'token': token, 'csrf': csrf, 'id': me['user']['id'], 'email': email}

    def call(self, a, method, path, data=None):
        return self.app.dispatch(method, path, data, a['token'], a['csrf'])

    def save(self, a, **changes):
        me = self.call(a, 'GET', '/me')
        return self.call(a, 'PATCH', '/me/profile', {'version': me['version'], **changes})

    def ready(self, a, student_id=None):
        self.save(a, profile={'nickname': '测试同学', 'age': 21, 'country': '测试国家', 'country_visible': False, 'zodiac': '双子座', 'zodiac_visible': False, 'interests': ['桌游', '观鸟']}, private={'student_id': student_id or a['id'], 'whatsapp': '+60123456789', 'instagram': '@test_only'})
        self.call(a, 'POST', '/me/verification', {})
        self.app.moderate('approve-user', a['id'], 'test-reviewer')
        self.call(a, 'POST', '/me/profile/publish', {})

    def rejected(self, status, task):
        with self.assertRaises(Error) as context:
            task()
        self.assertEqual(context.exception.status, status, context.exception.message)

    def image(self):
        image = Image.new('RGB', (20, 30), 'green')
        exif = Image.Exif()
        exif[270] = 'sensitive EXIF text'
        output = io.BytesIO()
        image.save(output, format='JPEG', exif=exif)
        return output.getvalue()

    def test_code_replay_expiry_attempt_limits_and_session_revocation(self):
        a = self.account('alice')
        self.rejected(400, lambda: self.app.dispatch('POST', '/auth/verify', {'email': a['email'], 'code': self.codes[a['email']]}, ip='alice'))
        self.app.dispatch('POST', '/auth/email-code', {'email': 'bob@example.test'}, ip='bob')
        code = self.codes['bob@example.test']
        wrong = '000000' if code != '000000' else '999999'
        for _ in range(5):
            self.rejected(400, lambda: self.app.dispatch('POST', '/auth/verify', {'email': 'bob@example.test', 'code': wrong}, ip='bob'))
        self.rejected(400, lambda: self.app.dispatch('POST', '/auth/verify', {'email': 'bob@example.test', 'code': code}, ip='bob'))
        self.call(a, 'POST', '/auth/logout', {})
        self.rejected(401, lambda: self.call(a, 'GET', '/me'))
        c = self.account('carol')
        self.now += 604801
        self.rejected(401, lambda: self.call(c, 'GET', '/me'))

    def test_email_domain_rule_limits_signup_without_approving_status(self):
        self.assertEqual(self.app.dispatch('GET', '/config')['allowed_email_domains'], [])
        with patch.dict(os.environ, {'ALLOWED_EMAIL_DOMAINS': ' @Nottingham.edu.my , '}):
            self.assertEqual(self.app.dispatch('GET', '/config')['allowed_email_domains'], ['nottingham.edu.my'])
            for outsider in ('a@example.test', 'a@other.edu.my', 'a@evilnottingham.edu.my', 'a@nottingham.edu.my.evil.test', 'a@sub.nottingham.edu.my'):
                self.rejected(403, lambda: self.app.dispatch('POST', '/auth/email-code', {'email': outsider}, ip='d'))
                self.assertNotIn(outsider, self.codes)
                self.rejected(403, lambda: self.app.dispatch('POST', '/auth/verify', {'email': outsider, 'code': '123456'}, ip='d'))
            email = 'Student1@NOTTINGHAM.edu.my'
            self.app.dispatch('POST', '/auth/email-code', {'email': email}, ip='d')
            login = self.app.dispatch('POST', '/auth/verify', {'email': email, 'code': self.codes['student1@nottingham.edu.my']}, ip='d')
            me = self.app.dispatch('GET', '/me', token=login['_session'])
            # A school mailbox alone never grants student status: signing in only joins the review queue.
            self.assertEqual(me['verification']['status'], 'pending')
            with self.app.db.transaction() as db:
                self.assertFalse(self.app.eligible(db, me['user']['id']))
            self.assertFalse(self.app.dispatch('GET', '/config')['email_is_campus_verification'])

    def test_expired_code_and_email_rate_limit(self):
        for _ in range(3):
            self.app.dispatch('POST', '/auth/email-code', {'email': 'rate@example.test'}, ip='rate')
        self.rejected(429, lambda: self.app.dispatch('POST', '/auth/email-code', {'email': 'rate@example.test'}, ip='rate'))
        self.now += 601
        self.rejected(400, lambda: self.app.dispatch('POST', '/auth/verify', {'email': 'rate@example.test', 'code': self.codes['rate@example.test']}, ip='rate'))

    def test_unverified_denied_and_cannot_self_approve(self):
        a = self.account('alice')
        self.rejected(403, lambda: self.call(a, 'GET', '/profiles'))
        self.rejected(400, lambda: self.call(a, 'POST', '/me/verification', {'status': 'approved'}))
        self.rejected(400, lambda: self.save(a, profile={'owner_id': 'other'}))
        self.rejected(403, lambda: self.app.dispatch('PATCH', '/me/profile', {'version': 0}, token=a['token'], csrf='wrong'))

    def test_profile_version_private_encryption_and_public_whitelist(self):
        a, b = self.account('alice'), self.account('bob')
        self.ready(a, 'STUDENT-SECRET-123')
        self.ready(b)
        public = self.call(b, 'GET', '/profiles/' + a['id'])
        self.assertNotIn('country', public)
        self.assertNotIn('zodiac', public)
        for secret in ('student_id', 'email', 'whatsapp', 'instagram', 'STUDENT-SECRET-123'):
            self.assertNotIn(secret, json.dumps(public))
        with self.app.db.transaction() as db:
            row = db.execute('SELECT * FROM private_profiles WHERE user_id=?', (a['id'],)).fetchone()
            self.assertNotIn('STUDENT-SECRET', row['encrypted'])
            self.assertNotEqual(row['student_hash'], 'STUDENT-SECRET-123')
        me = self.call(a, 'GET', '/me')
        self.save(a, profile={'bio': '新的介绍'})
        self.rejected(409, lambda: self.call(a, 'PATCH', '/me/profile', {'version': me['version'], 'profile': {'bio': 'stale'}}))
        self.assertEqual(self.call(a, 'GET', '/me')['visibility'], 'draft')
        self.rejected(400, lambda: self.save(a, profile={'age': True}))

    def test_student_id_is_unique_and_changing_it_keeps_the_approval(self):
        # The owner approves the school email before any profile exists (2026-12-10),
        # so the student ID no longer decides or resets the approval.
        a, b = self.account('alice'), self.account('bob')
        self.ready(a, 'TEST123')
        self.rejected(409, lambda: self.save(b, private={'student_id': ' test123 '}))
        self.save(a, private={'student_id': 'TEST456'})
        me = self.call(a, 'GET', '/me')
        self.assertEqual(me['verification']['status'], 'approved')
        self.assertEqual(self.call(a, 'POST', '/me/profile/publish', {})['visibility'], 'published')

    def test_interests_normalization_preserves_rare_interests(self):
        a = self.account('alice')
        result = self.save(a, profile={'interests': [' 观鸟 ', 'VINYL', 'vinyl', '城市  漫步', '城市 漫步']})
        self.assertEqual(result['profile']['interests'], ['观鸟', 'VINYL', '城市 漫步'])
        self.rejected(400, lambda: self.save(a, profile={'interests': ['x'*31]}))
        self.rejected(400, lambda: self.save(a, profile={'interests': [str(i) for i in range(21)]}))

    def test_policy_approval_nickname_and_age_gate_publication(self):
        a = self.account('alice')
        with patch.dict(os.environ, {'MINIMUM_AGE': ''}):
            self.rejected(503, lambda: self.call(a, 'POST', '/me/profile/publish', {}))
        self.rejected(400, lambda: self.call(a, 'POST', '/me/profile/publish', {}))  # no nickname or age yet
        self.save(a, profile={'nickname': '测试', 'age': 21})
        self.rejected(403, lambda: self.call(a, 'POST', '/me/profile/publish', {}))  # still waiting for approval
        with patch.dict(os.environ, {'VERIFICATION_POLICY': ''}):
            self.rejected(503, lambda: self.app.moderate('approve-user', a['id'], 'test'))
        self.app.moderate('approve-user', a['id'], 'test')
        # Student ID, WhatsApp and Instagram are optional since 2026-12-10.
        self.assertEqual(self.call(a, 'POST', '/me/profile/publish', {})['visibility'], 'published')
        self.save(a, profile={'age': 16})
        self.rejected(400, lambda: self.call(a, 'POST', '/me/profile/publish', {}))  # under the minimum age

    def test_signing_in_joins_the_review_queue_and_approval_comes_before_the_profile(self):
        a = self.account('alice')
        me = self.call(a, 'GET', '/me')
        self.assertEqual((me['verification']['status'], me['profile'], me['private']), ('pending', {}, {}))
        self.app.moderate('approve-user', a['id'], 'test-reviewer')  # approvable with only the email
        self.assertEqual(self.call(a, 'GET', '/me')['verification']['status'], 'approved')
        self.rejected(409, lambda: self.call(a, 'POST', '/me/verification', {}))  # an approval cannot be reset by asking again
        # Signing in again changes nothing for an approved account...
        self.app.dispatch('POST', '/auth/email-code', {'email': a['email']}, ip='again')
        self.app.dispatch('POST', '/auth/verify', {'email': a['email'], 'code': self.codes[a['email']]}, ip='again')
        self.assertEqual(self.call(a, 'GET', '/me')['verification']['status'], 'approved')
        # ...nor for a rejected one, which can ask again without a student ID.
        b = self.account('bob')
        self.app.moderate('reject-user', b['id'], 'test-reviewer')
        self.app.dispatch('POST', '/auth/email-code', {'email': b['email']}, ip='bob2')
        self.app.dispatch('POST', '/auth/verify', {'email': b['email'], 'code': self.codes[b['email']]}, ip='bob2')
        self.assertEqual(self.call(b, 'GET', '/me')['verification']['status'], 'rejected')
        self.assertEqual(self.call(b, 'POST', '/me/verification', {})['status'], 'pending')

    def test_an_account_that_never_asked_joins_the_queue_at_its_next_sign_in(self):
        a = self.account('alice')
        with self.app.db.transaction() as db:  # an account from before 2026-12-10 that never submitted
            db.execute("UPDATE verifications SET status='unsubmitted' WHERE user_id=?", (a['id'],))
        self.app.dispatch('POST', '/auth/email-code', {'email': a['email']}, ip='later')
        self.app.dispatch('POST', '/auth/verify', {'email': a['email'], 'code': self.codes[a['email']]}, ip='later')
        self.assertEqual(self.call(a, 'GET', '/me')['verification']['status'], 'pending')

    def test_student_id_whatsapp_and_instagram_are_optional_and_can_be_removed(self):
        a = self.account('alice')
        saved = self.save(a, profile={'nickname': '测试', 'age': 21}, private={'whatsapp': '+60123456789'})
        self.assertEqual(saved['private'], {'whatsapp': '+60123456789'})
        self.assertEqual(self.save(a, private={'whatsapp': '', 'instagram': '  '})['private'], {})
        self.rejected(400, lambda: self.save(a, private={'whatsapp': '12345'}))  # a value that is given is still checked

    def test_photo_spoof_exif_idor_moderation_and_owner_only_deletion(self):
        a, b = self.account('alice'), self.account('bob')
        media = self.call(a, 'POST', '/media/upload-intents', {'kind': 'photo'})['id']
        self.rejected(400, lambda: self.call(a, 'POST', '/media/'+media+'/complete', {'_raw': b'<svg></svg>'}))
        self.rejected(400, lambda: self.call(a, 'POST', '/media/'+media+'/complete', {'_raw': b'x'*(MAX_BYTES+1)}))
        self.rejected(404, lambda: self.call(b, 'POST', '/media/'+media+'/complete', {'_raw': self.image()}))
        self.call(a, 'POST', '/media/'+media+'/complete', {'_raw': self.image()})
        self.rejected(404, lambda: self.call(b, 'GET', '/media/'+media))
        image = Image.open(io.BytesIO(self.call(a, 'GET', '/media/'+media)['_image']))
        self.assertFalse(image.getexif())
        self.app.moderate('approve-photo', media, 'test-reviewer')
        self.ready(a)
        self.ready(b)
        self.assertIn('_image', self.call(b, 'GET', '/media/'+media))
        self.rejected(404, lambda: self.call(b, 'DELETE', '/media/'+media))
        self.call(a, 'DELETE', '/media/'+media)
        self.rejected(404, lambda: self.call(a, 'GET', '/media/'+media))

    def test_concurrent_uploads_reserve_at_most_six_slots(self):
        a = self.account('alice')
        def reserve(_):
            try:
                return self.call(a, 'POST', '/media/upload-intents', {'kind': 'photo'})['id']
            except Error as e:
                return e.status
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(reserve, range(8)))
        self.assertEqual(sum(isinstance(x, str) for x in results), 6)
        self.assertEqual(results.count(409), 2)
        self.now += 901
        self.call(a, 'POST', '/media/upload-intents', {'kind': 'photo'})

    def test_block_report_pause_and_verification_expiry(self):
        a, b = self.account('alice'), self.account('bob')
        self.ready(a)
        self.ready(b)
        report = self.call(a, 'POST', '/reports', {'target_id': b['id'], 'category': 'harassment', 'details': '测试举报'})
        self.assertEqual(report['status'], 'pending')
        self.app.moderate('resolve-report', report['id'], 'test-reviewer')
        self.call(a, 'POST', '/blocks', {'target_id': b['id']})
        self.assertEqual(self.call(a, 'GET', '/profiles')['items'], [])
        self.assertEqual(self.call(b, 'GET', '/profiles')['items'], [])
        self.rejected(404, lambda: self.call(a, 'GET', '/profiles/'+b['id']))
        self.rejected(404, lambda: self.call(b, 'GET', '/profiles/'+a['id']))
        self.call(b, 'POST', '/me/profile/pause', {})
        self.assertEqual(self.call(b, 'GET', '/me')['visibility'], 'paused')
        self.now += 181*86400
        with self.app.db.transaction() as db:
            self.assertFalse(self.app.eligible(db, a['id']))

    def test_deletion_hides_immediately_cleanup_retry_and_backup_replay(self):
        a, b = self.account('alice'), self.account('bob')
        self.ready(a)
        self.ready(b)
        # A backup snapshot predates the deletion request.
        with self.app.db.transaction() as db:
            old_user = dict(db.execute('SELECT * FROM users WHERE id=?', (a['id'],)).fetchone())
        result = self.call(a, 'DELETE', '/me', {})
        self.rejected(401, lambda: self.call(a, 'GET', '/me'))
        self.rejected(404, lambda: self.call(b, 'GET', '/profiles/'+a['id']))
        self.app.cleanup()
        self.app.cleanup()
        self.assertEqual(self.app.dispatch('GET', '/me/deletion-status', {'receipt': result['receipt']})['status'], 'complete')
        # Restore software must replay separately retained deletion ledger first.
        with self.app.db.transaction() as db:
            db.execute('INSERT INTO users(id,email,campus,status,created_at) VALUES(?,?,?,?,?)', tuple(old_user[k] for k in ('id','email','campus','status','created_at')))
        self.app.cleanup()
        with self.app.db.transaction() as db:
            self.assertIsNone(db.execute('SELECT id FROM users WHERE id=?', (a['id'],)).fetchone())

    def test_deletion_requires_recent_verification_and_ban_revokes_sessions(self):
        a = self.account('alice')
        self.now += 601
        self.rejected(403, lambda: self.call(a, 'DELETE', '/me', {}))
        self.app.moderate('ban-user', a['id'], 'test-reviewer')
        self.rejected(401, lambda: self.call(a, 'GET', '/me'))

    def test_concurrent_code_redemption_only_one_session(self):
        email = 'race@example.test'
        self.app.dispatch('POST', '/auth/email-code', {'email': email}, ip='race')
        def redeem(_):
            try:
                self.app.dispatch('POST', '/auth/verify', {'email': email, 'code': self.codes[email]}, ip='race')
                return 200
            except Error as e:
                return e.status
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(redeem, range(4)))
        self.assertEqual(results.count(200), 1)
        self.assertEqual(results.count(400), 3)


if __name__ == '__main__':
    unittest.main()
