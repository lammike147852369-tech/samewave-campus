#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  printf '%s\n' '请先创建 .venv 并安装 server/requirements.lock。'
  exit 1
fi
# Local defaults so the owner can test verification and publishing end to end.
# A value already set in the environment wins. Production sets these explicitly.
: "${MINIMUM_AGE:=18}"
: "${VERIFICATION_POLICY:=nottingham-email-and-owner-review}"
export MINIMUM_AGE VERIFICATION_POLICY
.venv/bin/python scripts/check_environment.py
.venv/bin/python scripts/build_frontend.py
.venv/bin/python django_project/manage.py migrate --noinput
exec .venv/bin/python django_project/manage.py runserver 127.0.0.1:8000
