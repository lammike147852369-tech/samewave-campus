# 同频 Campus · SameWave Campus

[![License: AGPL v3](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB)
![Django 5.2 LTS](https://img.shields.io/badge/django-5.2%20LTS-092E20)

**A campus social web app that helps University of Nottingham Malaysia students find classmates who share their interests, then actually meet.**

Shy students often know the people around them only through feeds. SameWave is a small bridge inside one campus: a school-email login, a profile you control, a rule that ranks shared hobbies (including the rare ones), a private chat that opens only after you both follow each other, and events for a meal or a board game. The campus recorded on each account is `unm`. The project is independent of the university. Approving a school email is a manual review inside this app.

> **Status:** pre-1.0 and under active development. The flows below run locally and are covered by tests. Production acceptance is a separate checklist in [docs/IMPLEMENTATION.md](docs/IMPLEMENTATION.md). That file is a chronological log; later sections supersede earlier ones.

**Related site.** The maintainer also runs [groups.nottinghamsamewave.app](https://groups.nottinghamsamewave.app). This repository does not configure that host, so it is listed here as a related project.

<!-- TODO(maintainer): if https://groups.nottinghamsamewave.app is a deployment of this repository, replace the sentence above with the live demo URL and the commit it runs. -->

<!-- TODO(maintainer): add a current count of approved students, or any other traction figure you can stand behind. This README does not invent one. -->

## 中文简介

同频 Campus 面向诺丁汉大学马来西亚校区。同学用学校邮箱和验证码登录，人工审核通过后才填写资料。发现页按共同兴趣排序，小众兴趣权重更高；这是规则，接口标明不使用 AI，国家和星座不参与排序。关注是私密的，互相关注后才能私聊，联系方式由双方各自决定是否出示。校园广场支持文字、图片和短视频；活动用来约吃饭、桌游、运动、自习和见面。附近同学默认关闭，只在校园范围内保存约 200 米的格子。界面可切换中文和英文。本仓库不含真实用户资料。使用人数请维护者自行补充。

## Screenshots

Taken from a local development server on 13 December 2026. Every person is fictional (`@example.test`). The “local development build” and “Django connected” labels are the real development UI.

| Sign in | Discover · For you |
|---|---|
| [![Sign in with a campus email and a one-time code](docs/screenshots/login.png)](docs/screenshots/login.png) | [![Interest orbit: rarer shared hobbies sit closer](docs/screenshots/discover.png)](docs/screenshots/discover.png) |

Priya shares birdwatching with the viewer and sits on the inner ring. Omar shares the more common tag “Coffee” and sits further out. Jonah shares nothing and sits on the outer ring. Mei already follows the viewer back, so she appears under mutual follows and drops off the orbit.

| Square | Events |
|---|---|
| [![Campus Square posts](docs/screenshots/square.png)](docs/screenshots/square.png) | [![Board-game and coffee events](docs/screenshots/events.png)](docs/screenshots/events.png) |

| Profile | Chat after a mutual follow |
|---|---|
| [![Profile editor for a fictional student](docs/screenshots/profile.png)](docs/screenshots/profile.png) | [![Private chat that opens only after both students follow each other](docs/screenshots/chat.png)](docs/screenshots/chat.png) |

Phone layout (Discover):

![Discover on a phone, with the bottom tab bar](docs/screenshots/discover-mobile.png)

Nearby and video playback need a location inside the campus circle and a processed video file, so they are not in these stills. Both exist in the app; see the feature list.

## Features

All of this is in the current tree. Matching, chat, the Square, events, and nearby are server features with tests, not placeholders.

- **School-email sign-in, then a person approves the address.** A student enters an email and a 6-digit code (10 minutes, at most five attempts, rate-limited by email and IP). A new account, or an old account that never asked, lands in a review queue. Until the address is approved, the UI stays on a waiting page. `ALLOWED_EMAIL_DOMAINS` can restrict sign-up; the product decision for the real campus is `nottingham.edu.my`. The domain check is exact. A lookalike or a subdomain is rejected, and a full-width `＠` from a Chinese or Japanese keyboard is normalised before the check. Student sessions are separate from staff accounts. There is no password on the student account.
- **Profiles, private by default.** Publishing requires a nickname and an age that meets `MINIMUM_AGE`. Optional fields: major, year, a short bio, and up to 20 interest tags (30 characters each, free text, so a niche hobby is allowed). Country and star sign exist and stay hidden unless the student opts in. Student ID, WhatsApp, and Instagram are optional, encrypted with Fernet, and absent from public cards. Student IDs are de-duplicated with a separate HMAC key. An avatar plus up to six life photos, each up to 2 MB, are re-encoded and stripped of metadata, then held for review before anyone else can see them.
- **Discover.** One tab with three sub-tabs: **For you** (interest ranking), **Everyone** (cursor-paged list with search), and **Nearby**. For you returns at most 20 people. The response is `method: shared-interest-rules` and `ai: false`. There is no compatibility score. Country and star sign are not inputs.
- **Follow.** The button says Follow. The stored row is still the `Like` model and the `/likes` routes, so older mutual likes count as mutual follows. A follow is private: the other person learns about it only by following back. There is no follower count and no public list. Unfollowing ends the mutual state, the private chat, and any contact sharing.
- **Private chat.** Mutual follows can exchange messages. Message bodies are Fernet ciphertext in the database. The open thread polls every 5 seconds. Each person chooses, per channel, whether to show WhatsApp or Instagram, and can hide it again. The thread suggests an opening line from a shared interest, and either person can attach an invitation to an event both can see.
- **Campus Square.** Nickname-attributed posts, likes, comments, and one campus-wide live room. A post may carry up to four pictures or one video, not both. Pictures (JPEG, PNG, or WebP, up to 8 MB) are re-encoded to about 1600 px and a 400 px thumbnail, and EXIF, GPS, XMP, and ICC are dropped. Videos are at most 60 seconds and 50 MB, uploaded in 4 MB chunks that resume, then re-encoded by a separate worker to H.264/AAC MP4 (long side at most 1280 px, at most 30 fps) with a poster frame and no source metadata. Live-room images are deleted after 30 days. Posts and room messages can be reported.
- **Events.** A student can host a board-game night, a meal, a meetup, sport, a study session, or something else. Capacity is 2–50 including the host, the event is free, and members get a group chat. Cards show shared interest tags and which mutual follows are going. The host can cancel; the host cannot leave their own event. Invite-only events, waitlists, reminders, and payments are not built.
- **Nearby, off until a student turns it on.** Turning it off deletes the row. The server stores a cell of about 200 m after a random shift of 0–199 m on each axis, never the raw coordinates. Other students see only “within 500 m”, “within 1 km”, or “within 2 km”. It works only inside `CAMPUS_CENTER` / `CAMPUS_RADIUS_KM` (the code default is the Semenyih campus, 3 km). The page updates while it is open, at most every 5 minutes, and a position older than 30 minutes is hidden. One indexed query, at most 50 people.
- **Safety.** Block (either direction hides both people), report (the details are encrypted), pause a profile, and delete an account. Deletion must be requested within 10 minutes of an email login. It hides the profile, revokes sessions, returns a one-time receipt, and a cleanup job finishes the delete. Operator actions are written to an audit log.
- **Chinese and English.** The dictionaries are `frontend/i18n/zh.ts` and `frontend/i18n/en.ts`. A missing English key fails the TypeScript build. Star-sign values are stored in Chinese and translated for display.

### How “For you” ranks people

`django_project/campus/matching.py` scores each visible classmate by shared tags:

`1 + log(campus_size / tag_frequency)`

summed over the tags both people have. A tag is marked rare when at most `max(2, ceil(10% of the visible set))` people have it. Ties break with a SHA-256 of the viewer id and the candidate id, so the same person is not stuck at the top of every list. People you already follow mutually drop off the suggestion list and appear under mutual follows. Candidates must be on the same campus, active, approved, unexpired, published, and not blocked in either direction.

## Tech stack

Versions below are the ones pinned for development (`server/requirements.lock`, `frontend/package.json`).

| Layer | What the repo uses |
|---|---|
| Language | Python 3.12 or newer |
| HTTP API and pages | Django 5.2.19 (5.2 LTS line), served in production by gunicorn |
| Staff UI skin | django-simpleui 2026.1.13, offline static, usage reporting off |
| Student UI | Next.js 16.4.5 static export, React 19.2.4, TypeScript 5.9, pnpm 11.25 |
| Database | PostgreSQL through psycopg 3 in production; SQLite in `.runtime/` for local development |
| Profile secrets | `cryptography` Fernet for private fields and chat bodies; a separate HMAC key for student-ID de-duplication |
| Images | Pillow. Upload path re-encodes and strips metadata. Files go through a `PhotoStore` interface; the default store is a private local directory |
| Video | ffmpeg and ffprobe, in a `campus_video_worker` process in production, or a thread of the web process in development |
| Mail | `MAIL_MODE`: `development` (local JSON mailbox), `smtp`, or `azure` (Azure Communication Services, SMTP fallback on 429, 5xx, or connection failure) |
| Contract | [docs/openapi.json](docs/openapi.json), OpenAPI 3.1. The info block still says P0; the path list includes the later matching, chat, Square, events, nearby, and video routes |
| Tests | `unittest` for `server/`, Django `TestCase` for `campus`, Vitest and Testing Library for the UI. `python3 scripts/verify.py` runs them together with the typecheck, the production frontend build, Django `check`, and a migration dry-run |

## Architecture

The browser talks only to Django. Django serves the static Next.js export and `/api/v1`. Business rules stay in Python. The client validates for comfort; the server validates again.

```mermaid
flowchart TB
  UI["Browser<br/>Next.js static export · React 19<br/>Chinese and English"]
  Django["Django 5.2<br/>pages + /api/v1"]
  Core["server/core.py<br/>accounts, sessions, profile document,<br/>verification, blocks, reports, profile photos"]
  ORM["Django models<br/>UserInformation, follows, chat,<br/>Square, events, nearby, pictures, videos"]
  DB[("One database<br/>SQLite locally · PostgreSQL in production")]
  Files["PhotoStore<br/>local files today, swappable"]
  Worker["campus_video_worker<br/>ffmpeg, separate process"]
  Mail["Login codes<br/>local mailbox, SMTP, or Azure"]

  UI --> Django
  Django --> Core
  Django --> ORM
  Core --> DB
  ORM --> DB
  Core --> Files
  ORM --> Files
  Worker --> Files
  Worker --> DB
  Core --> Mail
```

Writes that touch both layers commit in one Django transaction, so a profile save does not land in only one of the two stores. Sessions last seven days. The session cookie is `HttpOnly` and `SameSite=Strict`. A state-changing request needs the Django CSRF token and a second campus CSRF token. Production turns on `Secure` cookies, HSTS, and HTTPS-only origins when `DJANGO_ENV=production`.

Public profile JSON is built from an allow-list (nickname, age, bio, major, year, interests, and country or star sign only when that student turned the field on). Email, student ID, and contact fields are not removed after the fact; they are never copied in.

## Repository structure

```
django_project/     Django project. campus/ is the app; campus_backend/ is settings and URLs
server/             Domain service, mail, photo store, legacy P0 dev server, server tests
frontend/           Next.js + React + TypeScript student app (one folder per feature)
deploy/self-host/   Example Ubuntu setup: PostgreSQL, Caddy, gunicorn, systemd units
docs/               OpenAPI contract, implementation log, these screenshots
scripts/            build_frontend.py, verify.py, environment check
account/, dist/     Earlier static prototypes, kept so the old entry points still resolve
```

Feature code in the UI lives under `frontend/features/` (`auth`, `profile`, `discover`, `match`, `chat`, `square`, `events`, `nearby`, `safety`). Copy for both languages lives in `frontend/i18n/`.

## Local setup

Prerequisites: **Python 3.12+**, **Node.js 20.9+**, **pnpm 11.25** (`corepack enable` picks up the `packageManager` field), and **ffmpeg** plus **ffprobe** (needed for Square videos and for `scripts/verify.py`).

1. **Clone**

   ```sh
   git clone https://github.com/lammike147852369-tech/samewave-campus.git
   cd samewave-campus
   ```

2. **Python environment**

   ```sh
   python3.12 -m venv .venv
   source .venv/bin/activate
   pip install -r server/requirements.lock -r server/requirements-dev.txt
   ```

3. **Frontend dependencies**

   ```sh
   cd frontend && pnpm install --frozen-lockfile && cd ..
   ```

4. **Environment.** The process does not read a `.env` file. With nothing set, development uses SQLite and a generated Django key under `.runtime/` (gitignored). To publish a profile locally, export a minimum age and a non-empty verification-policy label, and use the development mailbox:

   ```sh
   cp .env.example .env
   # Edit .env. For a local inbox, set MAIL_MODE=development.
   # The example file ships MAIL_MODE=disabled, which refuses to send codes.
   set -a; . ./.env; set +a
   export MINIMUM_AGE=18
   export VERIFICATION_POLICY=local-manual-review
   export MAIL_MODE=development
   ```

   Leave `ALLOWED_EMAIL_DOMAINS` unset if you want to sign in as `someone@example.test`. Setting it to the real campus domain rejects every other domain.

5. **Build, migrate, run**

   ```sh
   python scripts/build_frontend.py
   python django_project/manage.py migrate
   MAIL_MODE=development python django_project/manage.py runserver 127.0.0.1:8000
   ```

   Student app: http://127.0.0.1:8000/

   On macOS, `start-django.command` creates nothing by itself. If `.venv` exists it checks the environment, builds the frontend, migrates, and starts the server, filling in a local minimum age and verification-policy label when those variables are empty.

6. **Sign in as a fictional student.** Request a code for an `@example.test` address. Read it from the local mailbox, a JSON file under `.runtime/`:

   ```sh
   python django_project/manage.py campus_operator mailbox
   ```

   Approving that address is a local operator command. `queue` lists pending ids; `approve-user` records the reviewer name on the audit log. Both refuse to run unless `VERIFICATION_POLICY` is set. After approval, the student publishes a nickname and an age from the profile page.

   ```sh
   python django_project/manage.py campus_operator queue --reviewer local-dev
   python django_project/manage.py campus_operator approve-user USER_ID --reviewer local-dev
   ```

7. **Before a pull request**

   ```sh
   python scripts/verify.py
   ```

   That command is the local delivery check. It is not the production acceptance list in `docs/IMPLEMENTATION.md`.

## Environment variables

Names only. Comments, which values are required in production, and how to generate keys are in [`.env.example`](.env.example). Do not commit a filled-in `.env`.

| Name | Role |
|---|---|
| `DJANGO_ENV` | `development` or `production`. Production requires HTTPS cookie flags, HSTS, and PostgreSQL |
| `DJANGO_SECRET_KEY` | Django signing key, at least 50 characters. Development generates one under `.runtime/` if unset |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hosts. Required in production. Wildcards are rejected |
| `DJANGO_DATABASE_URL` | PostgreSQL URL. Required in production |
| `DJANGO_BEHIND_PROXY` | Set to `1` only when your own proxy sets `X-Forwarded-Proto` and appends `X-Forwarded-For` |
| `DJANGO_RUNTIME_DIR` | Photos, keys, and collected static files. Keep it outside the code directory on a server |
| `PROFILE_ENCRYPTION_KEY` | Fernet key for student ID, WhatsApp, Instagram, report text, and chat bodies |
| `STUDENT_HASH_KEY` | Separate secret for student-ID HMAC de-duplication |
| `ALLOWED_EMAIL_DOMAINS` | Optional comma-separated allow-list. Unset means any syntactically valid address, which is for local tests |
| `MINIMUM_AGE` | Profiles cannot be published until this is set |
| `VERIFICATION_POLICY` | Any non-empty label. Until it is set, an operator cannot approve a student |
| `CAMPUS_CENTER`, `CAMPUS_RADIUS_KM` | Nearby circle. Invalid values fail startup |
| `CAMPUS_VIDEO_WORKER` | `inline` (development default) or `service` (production default) |
| `FFMPEG_BINARY`, `FFPROBE_BINARY` | Only if the binaries are not on `PATH` |
| `MAIL_MODE` | `disabled`, `development`, `smtp`, or `azure` |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | SMTP, or the fallback when Azure mail fails as described above |
| `ACS_ENDPOINT`, `ACS_ACCESS_KEY`, `ACS_SENDER` | Azure Communication Services email |
| `APP_ENV`, `APP_ORIGIN`, `DATABASE_URL`, `CAMPUS_DATABASE_URL` | Legacy P0 dev server only. Do not set `CAMPUS_DATABASE_URL` on the Django app; student data uses `DJANGO_DATABASE_URL` |
| `NODE_BINARY` | Node.js path for `scripts/verify.py` when `node` is not on `PATH` |

Keep `PROFILE_ENCRYPTION_KEY` and `STUDENT_HASH_KEY` outside database backups. Without them the ciphertext cannot be read, which is also what protects a leaked backup.

## Deployment notes

`deploy/self-host/` is an example for a fresh Ubuntu host: PostgreSQL, Caddy, gunicorn on a Unix socket, a video worker unit, and timers for cleanup and backup. Read the scripts before running them. A green `scripts/verify.py` on a laptop is separate from the production acceptance list.

In production, run `migrate` on each release, use PostgreSQL, install ffmpeg, and run `python django_project/manage.py campus_video_worker` beside the web process. Picture uploads are up to 8 MB, so the proxy in front of that route needs a little headroom; video chunks are 4 MB. Schedule the cleanup command. Back up the database and the runtime directory, and store the two data keys somewhere else.

## Privacy

This repository has no real student database, uploads, or mailbox. Names in tests and in `docs/screenshots/` are fictional. `.gitignore` excludes `.env`, `.runtime/`, keys, and SQLite files. Do not commit them.

If you self-host, you are the controller for your users’ data: the privacy law that applies to you, your own notice, and moderation. Set `MINIMUM_AGE` (18 is the figure the product notes recommend) and a real `VERIFICATION_POLICY` before anyone else can publish a profile.

## Roadmap

Confirmed direction that is not built yet, from [PRODUCT.md](PRODUCT.md):

- Interest matching that uses a model and still explains the shared interests. Today’s ranker is the rule above, and the API says so.
- Instagram connected under that platform’s own permission model. The profile field exists; there is no OAuth client.
- A native app and a store listing. A PWA is something to evaluate after the website is doing the job.
- Events that are invite-only, waitlisted, reminded, or paid.
- Later date tools (couple games, restaurant suggestions) that call a hosted model and read an updatable place list.
- A real university identity system. Today an operator approves a school email by hand.

Still open in the implementation log: key rotation, object storage behind `PhotoStore` (the interface is there; the default is local disk), operator MFA, and more than one reviewer role. Chat polls every 5 seconds.

Anonymous Square posts were considered and declined. The product is meant to be names on a small campus.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md). Please open an issue before a large change. Every behaviour change needs a test, and `python scripts/verify.py` has to pass. User-visible strings go in both language files. The first pull request has to sign the [Contributor License Agreement](CLA.md) (Apache-style individual CLA, via CLA Assistant). You keep your copyright and grant the maintainer a licence that includes relicensing.

Report security issues through GitHub private vulnerability reporting. See [SECURITY.md](SECURITY.md). Please test only a local or self-hosted instance you control.

## License

Copyright © 2026 Lin Genghao (Mike Lam).

同频 Campus is free software under the **GNU Affero General Public License v3.0**. See [LICENSE](LICENSE).

You can use, modify, and self-host it. If you run a modified version as a network service, the AGPL requires you to offer that version’s source to the people who use the service.

The maintainer plans an official hosted service. That service’s configuration and operator tooling are not in this repository. The code here stays under the AGPL.
