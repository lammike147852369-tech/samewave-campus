import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('campus_environment', ROOT / 'scripts/check_environment.py')
environment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(environment)


class EnvironmentTest(unittest.TestCase):
    def test_project_environment_is_isolated(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            venv = root / '.venv'
            venv.mkdir()
            (venv / 'pyvenv.cfg').write_text('include-system-site-packages = false\n')
            self.assertEqual(environment.validate_prefix(venv, '/base-python', root), venv.resolve())

    def test_base_and_other_project_environments_are_rejected(self):
        with self.assertRaises(RuntimeError):
            environment.validate_prefix('/same', '/same')
        with self.assertRaises(RuntimeError):
            environment.validate_prefix('/another-project/.venv', '/base-python')

    def test_system_packages_must_not_be_inherited(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            venv = root / '.venv'
            venv.mkdir()
            for contents in ('include-system-site-packages = true\n', ''):
                (venv / 'pyvenv.cfg').write_text(contents)
                with self.assertRaises(RuntimeError):
                    environment.validate_prefix(venv, '/base-python', root)


if __name__ == '__main__':
    unittest.main()
