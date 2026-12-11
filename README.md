# 同频 Campus · SameWave Campus

**A campus-only social and friendship app that helps shy students meet people who share their interests, online first and then in real life.**

Many students find it hard to talk to strangers, and social media can make in-person socialising feel even harder. 同频 Campus ("same wavelength") is meant to be a bridge. Everyone in it belongs to the same campus. You find classmates through shared interests, including the niche ones, and the app nudges you toward low-pressure real-life meetups.

> **Status:** early-stage and under active development. The core features below work and are covered by tests. Expect breaking changes.

## Screenshots

<!-- TODO: add screenshots (use fictional demo data only, never real users) -->
| Discover | Square | Events |
|---|---|---|
| _screenshot placeholder_ | _screenshot placeholder_ | _screenshot placeholder_ |

## Features

- **School-email sign-in, then approval.** Students log in with just their school email and a one-time code; you can restrict sign-up to your campus domain. Each new account waits on a "waiting for approval" page until an admin approves the email in the review queue, and only then fills in a profile. Student accounts are separate from admin accounts.
- **Profiles with privacy by default.** Only a nickname and an age are required. Profiles can also hold a major, year, bio and up to 20 interest tags. The country and star-sign fields can be hidden. Optional private fields (student ID, WhatsApp, Instagram) are encrypted at rest and never appear on public cards.
- **Verification and moderation.** An owner-only review queue lets admins approve students and photos, handle reports, remove posts and ban users. Every decision goes into an audit log.
- **Interest matching.** Shown as the "For you" tab inside Discover, next to "Everyone" and "Nearby". Students are ranked by shared tags.
- **Follow.** Follow a classmate from any profile: a Square post author, Discover, or an event attendee. Follows are private until mutual, and a mutual follow opens a private chat.
- **Private chat.** Students who follow each other can chat and choose to share contact details.
- **Campus Square.** A public feed for posts, likes and comments, plus a campus-wide chat room. Posts can carry pictures; the server re-encodes them and strips all metadata, including GPS.
- **Square videos.** A post can carry one video (or pictures, not both), up to 60 seconds and 50 MB. Videos upload in 4 MB pieces that resume after a dropped connection. A background worker re-encodes them to H.264 MP4 (at most 1280 px and 30 fps) and strips all metadata, including the place they were filmed.
- **Events and meetups.** Students can host board games, dinners or walks, set a group size and chat with members.
- **Nearby (opt-in).** This is off by default. It only works inside a configured campus circle, stores a coarse grid cell rather than coordinates, and expires automatically.
- **Safety tools.** Block, report, pause your profile and delete your account.
- **Chinese and English interface.**

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, Django 5.2 LTS, django-simpleui (admin) |
| Frontend | Next.js 16 (static export), React 19, TypeScript, pnpm |
| Database | PostgreSQL (production), SQLite (local development) |
| Images | Pillow (resize, compress, strip metadata); storage interface swappable to object storage |
| Video | ffmpeg / ffprobe (format check, re-encode, poster frame), run by a separate background worker |
| Crypto | `cryptography` (Fernet) for private fields, HMAC for student-ID de-duplication |
| Serving | gunicorn behind a reverse proxy (an example Caddy setup is in `deploy/self-host/`) |
| Tests | Python `unittest` / Django test runner, Vitest |

Repository layout:

```
django_project/   Django project (campus app: API, models, matching, square, events, nearby, moderation)
server/           Student service layer, mail sending, legacy P0 dev server, tests
frontend/         Next.js + React + TypeScript student app
deploy/self-host/ Example server scripts (Ubuntu + PostgreSQL + Caddy + systemd)
docs/             OpenAPI contract, implementation notes
scripts/          Build and verification scripts
dist/, account/   Earlier static prototypes (kept for reference)
```

## Local setup

Prerequisites: **Python 3.12**, **Node.js 20.9+**, **pnpm** (`corepack enable`) and **ffmpeg** (macOS: `brew install ffmpeg`; Ubuntu: `sudo apt install ffmpeg`).

1. **Clone the repo**
   ```sh
   git clone https://github.com/lammike147852369-tech/samewave-campus.git
   cd samewave-campus
   ```
2. **Create a Python environment and install dependencies**
   ```sh
   python3.12 -m venv .venv
   source .venv/bin/activate
   pip install -r server/requirements.lock -r server/requirements-dev.txt
   ```
3. **Install frontend dependencies**
   ```sh
   cd frontend && pnpm install --frozen-lockfile && cd ..
   ```
4. **Configure the environment.** Development works with no settings at all: it uses local SQLite and a generated key, both stored in `.runtime/`, which Git ignores. To change anything, copy the example file and load it:
   ```sh
   cp .env.example .env
   set -a; . ./.env; set +a     # the app does not read .env by itself
   ```
5. **Build the frontend, migrate and run**
   ```sh
   python scripts/build_frontend.py
   python django_project/manage.py migrate
   python django_project/manage.py createsuperuser   # admin account (separate from student accounts)
   MAIL_MODE=development python django_project/manage.py runserver 127.0.0.1:8000
   ```
   - Student app: http://127.0.0.1:8000/
   - Admin: http://127.0.0.1:8000/admin/
6. **Log in as a test student.** Use a fictional address such as `alice@example.test`. In development mode, no email is sent. Read the code from the local test mailbox, then approve the new account at http://127.0.0.1:8000/admin/moderation/ (needs `VERIFICATION_POLICY` set) so its profile opens:
   ```sh
   python django_project/manage.py campus_operator mailbox
   ```
7. **Run all checks before opening a PR**
   ```sh
   python scripts/verify.py
   ```

On macOS you can also double-click `start-django.command`.

## Environment variables

Every variable, with a comment, is listed in [`.env.example`](.env.example). The main ones:

| Variable | Required in production | Purpose |
|---|---|---|
| `DJANGO_ENV` | yes (`production`) | Turns on HTTPS-only cookies and HSTS, and requires PostgreSQL |
| `DJANGO_SECRET_KEY` | yes | Django signing key (50+ characters) |
| `DJANGO_ALLOWED_HOSTS` | yes | Your domain(s), comma-separated |
| `DJANGO_DATABASE_URL` | yes | `postgresql://…` connection URL |
| `PROFILE_ENCRYPTION_KEY` | yes | Fernet key for private profile fields |
| `STUDENT_HASH_KEY` | yes | HMAC secret for student-ID de-duplication |
| `ALLOWED_EMAIL_DOMAINS` | recommended | Restricts sign-up to your school's email domain |
| `MINIMUM_AGE`, `VERIFICATION_POLICY` | to publish profiles | Product rules; profiles stay unpublished until both are set |
| `MAIL_MODE` + `SMTP_*` / `ACS_*` | yes | How login codes are emailed |
| `CAMPUS_CENTER`, `CAMPUS_RADIUS_KM` | for Nearby | Your campus location and radius |
| `DJANGO_BEHIND_PROXY`, `DJANGO_RUNTIME_DIR` | usually | Reverse-proxy headers; data folder outside the code |

Keep `PROFILE_ENCRYPTION_KEY` and `STUDENT_HASH_KEY` backed up somewhere other than your database backups. Without them, encrypted fields can't be read, and a leaked backup stays protected.

## Deployment notes

- Run with gunicorn behind a reverse proxy that terminates TLS:
  ```sh
  pip install -r server/requirements.lock -r server/requirements-production.txt
  gunicorn --chdir django_project campus_backend.wsgi:application --bind 127.0.0.1:8001
  ```
- Use **PostgreSQL** in production. Run `migrate` and `collectstatic` on every release.
- Give each app on a shared server its own directory, env file, port and database.
- Allow image uploads of up to about 9 MB on the picture upload paths in your proxy. Video pieces are 4 MB, so they fit the normal limit.
- Install **ffmpeg** and run the video worker next to the web app: `python django_project/manage.py campus_video_worker` (example unit with memory and CPU limits: `deploy/self-host/samewave-video.service`). In development, videos are processed in a thread of the web app instead (`CAMPUS_VIDEO_WORKER=inline`, the default when `DJANGO_ENV=development`).
- Schedule the hourly cleanup command (see `deploy/self-host/samewave-cleanup.*`), and back up the database and the runtime folder.
- `deploy/self-host/` contains example scripts for Ubuntu 24.04 with PostgreSQL, Caddy and systemd. Read them before running anything; they assume a fresh server.

## Privacy and data

- **This repository contains no real user data.** All names, photos and profiles in the code, tests and screenshots are fictional. Never commit databases, uploads, logs, `.env` files or keys; `.gitignore` already excludes them.
- **If you self-host, you are the data controller for your users.** You are responsible for their data, for complying with the privacy laws that apply to you (for example Malaysia's PDPA or the GDPR), for your own privacy policy and terms, and for moderation. The authors take no responsibility for any self-hosted instance.
- This is a social and dating-adjacent product. Set `MINIMUM_AGE` (18 is recommended) and a real verification policy before going live.

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md). Contributors must sign the [Contributor License Agreement](CLA.md) before a PR can be merged.

## Security

Please **do not** open public issues for vulnerabilities. See [SECURITY.md](SECURITY.md) for how to report privately.

## License

同频 Campus is free software, licensed under the **GNU Affero General Public License v3.0**. See [LICENSE](LICENSE).

Copyright © 2026 Lin Genghao (Mike Lam).

You may use, modify and self-host it. If you run a modified version as a network service, the AGPL requires you to make your modified source code available to that service's users.

**An official hosted version run by the author is planned.** The hosted service's own configuration, branding and operator tooling are not part of this repository. The code here stays open source under the AGPL.
