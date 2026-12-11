"""Local delivery gate. Any failed subprocess prevents success."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    node = os.environ.get('NODE_BINARY') or shutil.which('node')
    if not node:
        raise SystemExit('Node.js is required for JavaScript syntax verification')
    if not (shutil.which('ffmpeg') and shutil.which('ffprobe')):
        raise SystemExit('ffmpeg and ffprobe are required for the Square video tests (macOS: brew install ffmpeg)')
    required = ['每次改动', '测试', '全部通过', 'Git commit', '2026-10-30']
    rules = (ROOT / 'AGENTS.md').read_text()
    for term in required:
        if term not in rules:
            raise SystemExit('Missing persistent workflow requirement: ' + term)
    commands = [
        [sys.executable, '-m', 'unittest', 'discover', '-s', 'server/tests', '-v'],
        [node, 'frontend/node_modules/typescript/bin/tsc', '--project', 'frontend/tsconfig.json', '--noEmit'],
        [node, 'frontend/node_modules/vitest/vitest.mjs', 'run', '--root', 'frontend'],
        [sys.executable, 'scripts/build_frontend.py'],
        [sys.executable, 'django_project/manage.py', 'check'],
        [sys.executable, 'django_project/manage.py', 'makemigrations', '--check', '--dry-run'],
        [sys.executable, 'django_project/manage.py', 'test', 'campus', '--noinput'],
        [node, '--check', 'account/app.js'],
        [node, '--check', 'dist/app.js'],
    ]
    for command in commands:
        subprocess.run(command, cwd=ROOT, check=True)
    import json
    spec = json.loads((ROOT / 'docs/openapi.json').read_text())
    if spec.get('openapi') != '3.1.0' or not spec.get('paths'):
        raise SystemExit('OpenAPI contract missing or invalid')
    tracked = subprocess.run(['git', 'ls-files'], cwd=ROOT, text=True, capture_output=True, check=True).stdout.splitlines()
    if any(name.startswith('.runtime/') or name == '.env' or name.endswith(('.key','.sqlite3')) for name in tracked):
        raise SystemExit('Runtime secrets/data must not be tracked')
    print('All local delivery checks passed. Production acceptance is a separate gate.')


if __name__ == '__main__':
    main()
