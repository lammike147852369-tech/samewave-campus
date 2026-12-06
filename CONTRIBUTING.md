# Contributing to 同频 Campus

Thanks for helping! This guide covers how to run the project, the code style, and the pull-request process.

## 1. Before you start

- For anything bigger than a small fix, **open an issue first** so we can agree on the approach.
- Report security problems **privately**, as described in [SECURITY.md](SECURITY.md), not in issues.
- **Never commit real personal data.** Use fictional names and `@example.test` email addresses in tests, fixtures and screenshots. Never commit `.env` files, keys, databases, uploads or logs.

## 2. Running the project

Follow **Local setup** in the [README](README.md#local-setup). In short:

```sh
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r server/requirements.lock -r server/requirements-dev.txt
cd frontend && pnpm install --frozen-lockfile && cd ..
python scripts/build_frontend.py
python django_project/manage.py migrate
MAIL_MODE=development python django_project/manage.py runserver 127.0.0.1:8000
```

Run the full check suite (backend tests, frontend tests, type check, production build, Django checks, migrations check):

```sh
python scripts/verify.py
```

## 3. Code style

- **Every change comes with tests.** New behaviour needs a test, and a bug fix needs a test that fails without the fix. `scripts/verify.py` must pass.
- **Python:** follow the existing style (PEP 8, 4-space indent, lines up to about 120 characters). Keep secrets and settings in environment variables, never in code.
- **TypeScript/React:** strict TypeScript, function components, one folder per feature under `frontend/features/`. Put user-facing text in `frontend/i18n/` for **both** Chinese and English.
- **Database:** every model change ships with a Django migration (`makemigrations`). Never edit a migration that has already been released.
- **Privacy by default:** private fields stay encrypted and out of public API responses. Any new location or photo feature needs an opt-in and data minimisation.
- Keep changes focused. Don't reformat files you aren't otherwise changing.

## 4. Pull-request process

1. Fork the repo and create a branch from `main`, e.g. `feat/event-reminders` or `fix/chat-scroll`.
2. Make your change with tests, and run `python scripts/verify.py` until it passes.
3. Write clear commit messages in the imperative mood ("Add event reminders").
4. Open a PR that describes **what** changed and **why**, how you tested it, and screenshots for UI changes (fictional data only).
5. **Sign the CLA.** The CLA Assistant bot comments on your first PR; follow its link to sign. PRs can't be merged until the CLA is signed. You sign once, and it covers all your future contributions.
6. A maintainer will review. Please respond to the feedback; once checks pass and the PR is approved, it gets merged.

## 5. Contributor License Agreement (CLA)

Before your contribution can be accepted, you must agree to the [同频 Campus Contributor License Agreement](CLA.md), which is based on the Apache Individual CLA.

**Why:** you keep the copyright in your contribution. You grant the project owner, Lin Genghao (Mike Lam), a broad licence to it, **including the right to relicense it** under other terms, such as for the official hosted service or a future licence change. This lets the project stay open source under the AGPL while also supporting the official hosted version.

Signing goes through [CLA Assistant](https://cla-assistant.io) on your first pull request. If you contribute on behalf of an employer, make sure you are authorised to sign. Contact the maintainer if a corporate agreement is needed.

## 6. Code of conduct

Be respectful and constructive. Harassment of any kind is not tolerated in issues, PRs or discussions. Maintainers may remove content or block users who break this rule.
