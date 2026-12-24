# Ivory & Oak Dental

A dental clinic website and front-desk system built with Django. Patients book online against live availability. Staff manage patients, appointments and the day's calendar from a dashboard.

Ivory & Oak is a fictional clinic. All names, phone numbers and e-mail addresses in the demo data are made up.

![Home page](docs/screenshots/01-home.png)

## Features

### Public website
- Home, treatments with prices, team and photo credits pages, with photos throughout.
- Interactive home page: a rotating headline, a live "Open now" label in the clinic's time zone, a treatment explorer with tabs, a before/after whitening slider, auto-playing patient reviews, a photo gallery with a full-screen viewer, and a searchable FAQ.
- Treatments page: filter by category or search as you type. Team page: pick a day to see who is in.
- Motion that stays out of the way: content fades in as it scrolls into view, photos tilt with the pointer, cards light up under the cursor, and numbers count up. All of it switches off for visitors who prefer reduced motion, and every page still works without JavaScript.
- A four-step booking wizard: treatment, dentist (or "no preference"), date and time, then contact details.
- Live free times that respect opening hours, the lunch break, each dentist's working days, and existing bookings.
- A booking confirmation page with an "Add to calendar" `.ics` download.
- "Manage my booking": patients find a booking with its reference and e-mail, and can cancel up to 2 hours before.
- Spam protection with a honeypot field. Each slot is re-checked inside a database transaction, so two patients cannot book the same time.

### Staff dashboard
- **Overview:** today's schedule, online requests waiting for confirmation, active patients and this month's revenue. Confirm, check in and complete visits in one click.
- **Patients (customers):** add, edit, search as you type, filter, sort and export to CSV. "Remove" archives a patient and cancels their upcoming visits; it can be undone. "Delete" removes the patient and their history permanently.
- **Appointments:** create, edit, reschedule and delete. The form shows the dentist's free times and blocks double bookings. Statuses run from pending to confirmed, checked in and completed, plus cancelled and no-show.
- **Calendar:** day view with one column per dentist, and a week view. Click an empty time to book it.
- **Team and treatments:** working days and hours per dentist, which treatments they offer, durations and prices.
- **Demo mode:** one-click demo login and a "Reset demo data" button.

### Under the hood
- Django 5.2 LTS, server-rendered templates, and plain JavaScript with no build step.
- Hand-written CSS that works from small phones to wide desktops.
- Responsive WebP photos from Unsplash, lazy-loaded with `srcset`. See [Photo credits](#photo-credits).
- 153 automated tests covering scheduling, booking, the dashboard, the photos and the demo data.

## Run it locally

You need Python 3.12 or newer.

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py seed_demo
.venv\Scripts\python.exe manage.py runserver
```

macOS or Linux:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo
.venv/bin/python manage.py runserver
```

Open http://127.0.0.1:8000. For the staff side, open http://127.0.0.1:8000/accounts/login/ and choose **Continue as demo receptionist**, or sign in as `demo` with password `demo12345`.

`seed_demo` replaces all clinic data with 13 treatments, 4 dentists, 360 patients and about 1,300 appointments, from five weeks back to a week past the online booking horizon. Each date's diary depends on the date alone, so the data comes out the same whichever day it is loaded.

Run the tests:

```bash
python manage.py test
```

## Deploy to Vercel

Vercel detects Django from `manage.py` and serves the app through `config/wsgi.py`. It also runs `collectstatic` during the build and serves `/static/` from its CDN. You do not need a build command.

1. Push this folder to a GitHub repository.
2. In Vercel, choose **Add New > Project** and import the repository. The framework preset is detected as Django.
3. Under **Environment Variables**, add `DJANGO_SECRET_KEY` with a long random string. You can skip this when a Postgres database is connected (see below). To make one:
   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(50))"
   ```
4. Choose **Deploy**.

Or use the Vercel CLI from this folder: `vercel` for a preview deployment, then `vercel --prod`.

### Database

Without a database URL, each Vercel function instance creates its own SQLite database in `/tmp` when it starts, then migrates it and loads the demo data. This needs no setup, but the instances do not share changes, and a new instance starts from the demo data. Two things keep the demo consistent for a visitor anyway:

- The demo diary for each date is the same on every instance, so a time that is free on one is free on all of them.
- A signed cookie (`io_carry`) holds the last six appointments the visitor booked, cancelled or changed, with their latest state. Each request first writes them into whichever instance serves it (`clinic/carry.py`). A patient can book, come back days later on another instance, cancel, and see the time free again. Changes to patients and to the clinic setup are not carried.

`/healthz/` shows `"per_instance": true` and an instance id while the demo runs this way.

For a real clinic, or for every change to persist for every visitor, add a Postgres database and redeploy. The live demo uses Neon's free plan from the Vercel Marketplace (**Storage**, then **Create Database**, then **Neon**), in the Washington, D.C. region next to the functions. The integration sets `DATABASE_URL`, which goes through Neon's connection pooler; the app also reads `POSTGRES_URL`. On first boot the app applies migrations and seeds the empty database under a transaction-level advisory lock, so instances that start together don't race. With a shared database the cookie is not used, and `/healthz/` shows `"database": "postgresql"` and `"per_instance": false`.

### Environment variables

| Variable | Required | Purpose |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Recommended | Signs logins and booking sessions. Without it, the app makes a private key from the database URL. With no database URL either, it uses the public key in `config/settings.py`, which is only fit for a demo. |
| `DATABASE_URL` or `POSTGRES_URL` | No | Postgres connection URL. Without it, the throwaway SQLite database above is used. |
| `CLINIC_TIMEZONE` | No | Clinic time zone for opening hours. Default `Asia/Singapore`. |
| `CLINIC_CURRENCY` | No | Currency symbol. Default `$`. |
| `DEMO_MODE` | No | `1` (default) shows the demo banner, demo login and reset button. Set `0` for a real clinic. |
| `CRON_SECRET` | No | Limits the nightly demo refresh to calls that carry this secret (see below). Use at least 16 random characters. |
| `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_PASSWORD`, `DJANGO_SUPERUSER_EMAIL` | No | Creates a Django admin account for `/admin/` on first boot. |
| `DJANGO_ALLOWED_HOSTS` | No | Extra host names, comma-separated, for a custom domain. `*.vercel.app` already works. |
| `SEED_DEMO_DATA` | No | Set `0` to start with an empty database instead of demo data. |

`.env.example` lists the same variables.

### Nightly demo refresh

`vercel.json` schedules a daily call to `/cron/refresh-demo/` at 19:00 UTC (3:00 AM in Singapore, or up to an hour later on Vercel's Hobby plan). The app then marks visits that are over as completed or no-show, and fills the days that came within reach since the last run. Without it, the diary would end 52 days after the demo data was loaded, and past visits would keep their old status.

The refresh removes nothing. Bookings, cancellations and all other changes stay until someone chooses **Reset demo data** in the dashboard, which replaces everything.

With `CRON_SECRET` set, Vercel sends it as a bearer token and the app refuses any other call. Without it, the app accepts calls with Vercel Cron's user agent. A faked call does no harm, because a second run on the same day changes nothing. With `DEMO_MODE=0` the address always refuses. The SQLite demo already starts fresh with each new instance.

## Project structure

```
config/            settings, URLs, WSGI entry point (Vercel)
clinic/
  models.py        Service, Dentist, Patient, Appointment
  photos.py        the site's photos: files, alt text, focal points and credits
  scheduling.py    opening hours, free slots, overlap checks, calendar layout
  forms.py         staff forms and the public booking form
  views/public.py  website, booking wizard, manage booking, .ics
  views/dashboard.py  staff dashboard, JSON endpoints, demo and cron
  demo.py          demo data generator (seed_demo)
  bootstrap.py     migrate and seed on cold start
  tests/           automated tests
templates/         site/ (public pages), dashboard/, registration/
static/            css/app.css, js/app.js, img/ (img/photos/ holds the WebP photos)
docs/              screenshots, portfolio notes and photo credits
```

## Screenshots

| | |
| --- | --- |
| ![Booking](docs/screenshots/03-booking.png) | ![Dashboard](docs/screenshots/06-dashboard.png) |
| ![Calendar](docs/screenshots/10-calendar-day.png) | ![Patient](docs/screenshots/08-patient-detail.png) |
| ![Patients](docs/screenshots/07-patients.png) | ![New appointment](docs/screenshots/12-new-appointment.png) |

More, including mobile views, are in [docs/screenshots](docs/screenshots).

## Photo credits

The photos come from [Unsplash](https://unsplash.com) and are used under the [Unsplash License](https://unsplash.com/license). The site lists every photographer at `/credits/`, and [docs/CREDITS.md](docs/CREDITS.md) has the same list with links to the originals.

## Notes

- The site sends no e-mails or text messages. Confirmations are shown on screen and as a calendar file.
- This is a portfolio project, not medical software. Do not store real patient data in the demo.
