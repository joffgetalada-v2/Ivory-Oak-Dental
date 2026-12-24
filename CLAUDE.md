# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project

Ivory & Oak Dental: a Django 5.2 dental clinic site (public booking + staff dashboard) deployed on Vercel. See README.md for features and deployment.

## Commands (Windows, local venv `.venv`)

- Run: `.venv\Scripts\python.exe manage.py runserver`
- Tests: `.venv\Scripts\python.exe manage.py test` (all tests live in `clinic/tests/`)
- Reload demo data: `.venv\Scripts\python.exe manage.py seed_demo`
- Migrations: `.venv\Scripts\python.exe manage.py makemigrations clinic` then `migrate`

## Architecture

- One app, `clinic`. Public views in `clinic/views/public.py`, staff views in `clinic/views/dashboard.py`.
- `clinic/scheduling.py` holds all availability logic. Times are minutes since midnight in the clinic time zone. Slots step every 15 minutes (`SLOT_STEP_MINUTES`). Opening hours and the lunch break are in `CLINIC_OPENING_HOURS` and `CLINIC_BREAKS` in `config/settings.py`.
- Statuses that block a dentist's time: pending, confirmed, checked in, completed (`Appointment.BLOCKING_STATUSES`).
- Online bookings are created as pending, re-checked inside `transaction.atomic()` in `create_online_booking`.
- Vercel: `config/wsgi.py` calls `clinic.bootstrap.bootstrap()` at cold start (migrate, seed an empty DB, optional superuser). Without `DATABASE_URL`/`POSTGRES_URL` the DB is SQLite in `/tmp`, rebuilt per instance (`EPHEMERAL_DEMO_DB`). Sessions use signed cookies so logins survive instance changes.
- Per-instance demo DBs must agree. `seed_demo` draws each date's diary from random streams keyed by the date (`_rng(seed, day, ...)`), never by "today" or a running stream, and seeded rows have no `status_changed_at`. `test_seed.SeedAcrossDaysTests` guards this.
- No secret has to be set by hand: without `DJANGO_SECRET_KEY`, `SECRET_KEY` is made from `DATABASE_URL`; without `CRON_SECRET`, `/cron/refresh-demo/` accepts the `vercel-cron/` user agent, in demo mode only.
- The nightly job runs `demo.refresh_demo`, never `seed_demo`. It closes past visits and fills new days, and must not remove or undo anything visitors did: a patient books, comes back days later and cancels. It knows the loader's rows by their empty `status_changed_at`, so every view that creates or edits an appointment must set that field.
- `clinic/carry.py` keeps a visitor's own appointment changes in the signed `io_carry` cookie (newest 6) and its middleware writes them into each instance before the view. Any view that creates, changes or deletes an appointment calls `carry.remember` or `carry.forget`. It is off with a shared database.
- Front end: server-rendered templates, `static/css/app.css` and `static/js/app.js` (vanilla JS, progressive enhancement, no build step). Icons come from the `{% icon %}` tag in `clinic/templatetags/clinic_tags.py`.
- Photos: register each one in `clinic/photos.py` (key, alt text, sizes, focal point, Unsplash credit) and save it as `static/img/photos/<key>-<width>.webp`. Render with `{% photo 'key' sizes="..." %}` (lazy `srcset`; `priority=True` for the first screen, `alt=""` when decorative). A test fails if a registered file is missing or a file is unregistered. `docs/CREDITS.md` and `/credits/` list the photographers.
- Motion: the head sets `.js`; `app.js` adds `.fx` once photos and reveals are set up. `[data-reveal]` and `[data-reveal-group]` children start hidden under `.js`, and a CSS fallback shows them if the script fails. After its entrance an element gets `.is-settled`, so its own hover transitions work again. Each `init*` function in `app.js` runs inside `run()`, so one failure does not stop the rest. Respect `prefers-reduced-motion` in new effects.
- JSON endpoints: `book/slots/`, `dashboard/appointments/slots/`, and `appointment_status` when the request sends `X-Requested-With: fetch` or `Accept: application/json`.

## Gotchas

- Never name a folder `public` at any depth. Vercel serves `public/` from its CDN and leaves it out of the Python function, so templates there are missing in production (public pages returned 500 until `templates/public/` became `templates/site/`). A test guards this.
- Windows ignores filename case but Vercel's Linux doesn't: keep template and static paths exact.
- Postgres on Vercel goes through Neon's pooled URL (PgBouncer, transaction mode): no session-level state. `bootstrap()` uses `pg_advisory_xact_lock` inside `transaction.atomic()`; a session `pg_advisory_lock` can outlive its unlock and hang cold starts.

- Grid and flex children that hold wide tables or scroll strips need `minmax(0, 1fr)` or `min-width: 0`, or they push the page sideways.
- `#main` has `overflow-x: clip` so side reveals (`data-reveal="left|right"`) cannot widen the page on phones. Do not change it to `overflow: hidden`, which breaks the sticky filter bar.
- Write files with UTF-8 tools. A PowerShell `Set-Content` write once turned "–" and "·" into mojibake.
- The browser preview needs `.claude/launch.json` in the session's root folder (`C:\Projects\Python`), not in this folder.
