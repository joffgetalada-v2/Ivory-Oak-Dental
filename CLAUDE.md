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
- Vercel: `config/wsgi.py` calls `clinic.bootstrap.bootstrap()` at cold start (migrate, seed an empty DB, optional superuser). Without `DATABASE_URL`/`POSTGRES_URL` the DB is SQLite in `/tmp`, rebuilt per instance. Sessions use signed cookies so logins survive instance changes.
- Front end: server-rendered templates, `static/css/app.css` and `static/js/app.js` (vanilla JS, progressive enhancement, no build step). Icons come from the `{% icon %}` tag in `clinic/templatetags/clinic_tags.py`.
- JSON endpoints: `book/slots/`, `dashboard/appointments/slots/`, and `appointment_status` when the request sends `X-Requested-With: fetch` or `Accept: application/json`.

## Gotchas

- Never name a folder `public` at any depth. Vercel serves `public/` from its CDN and leaves it out of the Python function, so templates there are missing in production (public pages returned 500 until `templates/public/` became `templates/site/`). A test guards this.
- Windows ignores filename case but Vercel's Linux doesn't: keep template and static paths exact.

- Grid and flex children that hold wide tables or scroll strips need `minmax(0, 1fr)` or `min-width: 0`, or they push the page sideways.
- Write files with UTF-8 tools. A PowerShell `Set-Content` write once turned "–" and "·" into mojibake.
- The browser preview needs `.claude/launch.json` in the session's root folder (`C:\Projects\Python`), not in this folder.
