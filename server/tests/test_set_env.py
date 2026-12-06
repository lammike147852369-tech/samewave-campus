"""deploy/self-host/set-env.py edits the server env file safely; the email scripts never show secrets."""
import io
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'deploy/self-host'))
import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location('set_env', ROOT / 'deploy/self-host/set-env.py')
set_env = importlib.util.module_from_spec(spec)
spec.loader.exec_module(set_env)

KEY = 'AbC+def/GHI=' * 4


class SetEnvTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, 'samewave.env')
        Path(self.path).write_text('# comment\nDJANGO_ENV=production\nMAIL_MODE=disabled\nMAIL_MODE=old-duplicate\n')
        os.chmod(self.path, 0o640)

    def run_tool(self, text):
        with patch('sys.stdin', io.StringIO(text)):
            return set_env.apply(self.path, set_env.parse(sys.stdin))

    def test_replaces_and_appends_and_keeps_mode_640(self):
        names = self.run_tool(f'MAIL_MODE=azure\nACS_ACCESS_KEY={KEY}\n'
                              'SMTP_FROM="SameWave Campus <sender@gmail.com>"\n')
        self.assertEqual(names, ['ACS_ACCESS_KEY', 'MAIL_MODE', 'SMTP_FROM'])
        lines = Path(self.path).read_text().splitlines()
        self.assertEqual(lines[:3], ['# comment', 'DJANGO_ENV=production', 'MAIL_MODE=azure'])
        self.assertEqual(lines.count('MAIL_MODE=azure'), 1)
        self.assertNotIn('MAIL_MODE=old-duplicate', lines)
        self.assertIn(f'ACS_ACCESS_KEY={KEY}', lines)
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o640)

    def test_bash_reads_the_values_back_exactly(self):
        self.run_tool(f'ACS_ACCESS_KEY={KEY}\nSMTP_FROM="SameWave Campus <sender@gmail.com>"\n'
                      'ACS_ENDPOINT=https://example-acs.asiapacific.communication.azure.com\n')
        out = subprocess.run(['bash', '-c', 'set -a; . "$0"; set +a; printf "%s\\n" "$ACS_ACCESS_KEY" "$SMTP_FROM" "$ACS_ENDPOINT"',
                              self.path], capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertEqual(out, [KEY, 'SameWave Campus <sender@gmail.com>',
                               'https://example-acs.asiapacific.communication.azure.com'])

    def test_sets_the_allowed_hosts_list(self):
        names = self.run_tool('DJANGO_ALLOWED_HOSTS=campus.example.org,campus-vm.example.net\n')
        self.assertEqual(names, ['DJANGO_ALLOWED_HOSTS'])
        self.assertIn('DJANGO_ALLOWED_HOSTS=campus.example.org,campus-vm.example.net',
                      Path(self.path).read_text().splitlines())

    def test_refuses_unknown_names_and_unsafe_values(self):
        for text in ('DJANGO_SECRET_KEY=x\n', 'PATH=/tmp\n', 'SMTP_FROM=SameWave Campus <a@b.c>\n',
                     'SMTP_PASSWORD=$(reboot)\n', 'SMTP_PASSWORD="a`b`"\n', 'SMTP_PASSWORD=\n', '\n',
                     'SMTP_PASSWORD=a;b\n'):
            with self.subTest(text=text), self.assertRaises(SystemExit):
                self.run_tool(text)
        self.assertIn('MAIL_MODE=disabled', Path(self.path).read_text())  # unchanged after refusals

    def test_messages_never_contain_values(self):
        with self.assertRaises(SystemExit) as caught:
            self.run_tool('SMTP_PASSWORD=secret value with spaces\n')
        self.assertNotIn('secret', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
