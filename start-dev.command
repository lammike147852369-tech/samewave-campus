#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -x .venv/bin/python ]; then
  CAMPUS_PYTHON=.venv/bin/python
elif [ -x "$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3" ]; then
  CAMPUS_PYTHON="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"
else
  CAMPUS_PYTHON=python3
fi
export APP_ENV=development
export MAIL_MODE="${MAIL_MODE:-development}"
printf '%s\n' '同频 Campus 本机开发版：仅使用虚构资料。打开 http://127.0.0.1:5173'
exec "$CAMPUS_PYTHON" server/serve.py
