"""Full-width ＠ ． 。 and letters typed with Chinese or Japanese keyboards are converted before any check."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import Campus, Error  # noqa: E402


class EmailNormalizeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {'APP_ENV': 'development', 'ALLOWED_EMAIL_DOMAINS': 'nottingham.edu.my'})
        env.start()
        self.addCleanup(env.stop)
        self.sent = {}
        self.app = Campus(self.tmp.name, mailer=lambda e, c: self.sent.update({e: c}))

    def test_full_width_forms_become_the_normal_address(self):
        for typed in ('student＠nottingham.edu.my', 'student@nottingham。edu。my', 'student＠nottingham．edu．my',
                      'ｓｔｕｄｅｎｔ＠ＮＯＴＴＩＮＧＨＡＭ。ｅｄｕ。ｍｙ', 'student@nottingham｡edu｡my', '　student＠nottingham。edu。my　'):
            with self.subTest(typed=typed):
                self.assertEqual(self.app.email(typed), 'student@nottingham.edu.my')

    def test_lookalike_domains_are_still_refused_after_conversion(self):
        for typed in ('student＠nottingham。edu。my。evil。com', 'student＠fakenottingham。edu。my', 'student＠nottingham。edu'):
            with self.subTest(typed=typed), self.assertRaises(Error) as caught:
                self.app.email(typed)
            self.assertEqual(caught.exception.status, 403)

    def test_a_code_requested_with_full_width_characters_reaches_the_normal_address(self):
        self.app.issue_code({'email': 'student＠nottingham。edu。my'}, '203.0.113.5')
        self.assertEqual(list(self.sent), ['student@nottingham.edu.my'])
        code = self.sent['student@nottingham.edu.my']
        login = self.app.dispatch('POST', '/auth/verify', {'email': 'student＠nottingham。edu。my', 'code': code}, ip='203.0.113.5')
        self.assertIn('_session', login)  # logging in with the full-width form works too


if __name__ == '__main__':
    unittest.main()
