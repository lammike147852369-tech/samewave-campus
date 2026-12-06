"""Verify that backend dependencies are loaded from the project's isolated venv."""
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def validate_prefix(prefix, base_prefix, root=ROOT):
    expected = (Path(root) / '.venv').resolve()
    if Path(prefix).resolve() == Path(base_prefix).resolve():
        raise RuntimeError('未使用虚拟环境，请先 source .venv/bin/activate')
    if Path(prefix).resolve() != expected:
        raise RuntimeError('当前虚拟环境不属于此项目')
    config = expected / 'pyvenv.cfg'
    values = {}
    for line in config.read_text().splitlines():
        if '=' in line:
            key, value = line.split('=', 1)
            values[key.strip().lower()] = value.strip().lower()
    if values.get('include-system-site-packages') != 'false':
        raise RuntimeError('虚拟环境必须禁用系统 site-packages')
    return expected


def main():
    expected = validate_prefix(sys.prefix, sys.base_prefix)
    if sys.version_info < (3, 12):
        raise RuntimeError('当前后端需要 Python 3.12 或以上版本')
    for name in ('cryptography', 'PIL', 'psycopg', 'django', 'simpleui'):
        module = importlib.import_module(name)
        if not Path(module.__file__).resolve().is_relative_to(expected):
            raise RuntimeError('依赖未从项目虚拟环境加载：' + name)
    print(json.dumps({'isolated': True, 'python': sys.version.split()[0],
                      'executable': sys.executable, 'venv': str(expected)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
