# Adding Ivory & Oak Dental to the portfolio

The portfolio's "More builds and concepts" cards show a platform, client, country, a one-line summary, tags, a "Why it matters" line, a live link and a screenshot. Below is copy for each field, plus the images.

## Card copy

| Field | Value |
| --- | --- |
| Name | Ivory & Oak Dental |
| Client | Concept build |
| Platform | Django |
| Country | Concept (fictional clinic) |
| Live site | https://ivory-oak-dental-taupe.vercel.app/ |
| Summary | Interactive Django site for a dental clinic, with online booking against live availability and a staff dashboard for patients, appointments and the day's calendar. |
| Tags | Python, Django, PostgreSQL, JavaScript |
| Why it matters | Patients book a free time themselves, and the front desk confirms, reschedules and checks them in from one screen. |

Shorter summary, if the card needs one line: "Dental clinic site with live online booking and a staff dashboard."

## Images

Ready-made WebP files, 2880 × 1800 (retina 1440 × 900):

- `docs/portfolio/ivory-oak-dental.webp`: home page hero. Use this as the card image.
- `docs/portfolio/ivory-oak-dental-dashboard.webp`: staff overview.
- `docs/portfolio/ivory-oak-dental-calendar.webp`: day calendar.

The portfolio keeps its site images in `public/works/sites/`, so copy the card image to `public/works/sites/ivory-oak-dental.webp`.

## Example entry

Adjust the field names to match the portfolio's data file:

```ts
{
  name: "Ivory & Oak Dental",
  client: "Concept build",
  platform: "Django",
  country: "Concept",
  url: "https://ivory-oak-dental-taupe.vercel.app/",
  image: "/works/sites/ivory-oak-dental.webp",
  summary:
    "Interactive Django site for a dental clinic, with online booking against live availability and a staff dashboard for patients, appointments and the day's calendar.",
  tags: ["Python", "Django", "PostgreSQL", "JavaScript"],
  whyItMatters:
    "Patients book a free time themselves, and the front desk confirms, reschedules and checks them in from one screen.",
}
```

## Talking points

- **Booking that cannot double-book.** Free times come from opening hours, lunch breaks, each dentist's working days and existing appointments. The slot is checked again inside a database transaction when the patient submits.
- **Front-desk workflow.** Online requests arrive as pending. Staff confirm, check in and complete visits in one click, without a page reload.
- **Full patient records.** Add, edit, search as you type, archive and restore, delete, and export to CSV.
- **Serverless-friendly.** The live demo keeps its data in a free Neon Postgres database shared by every Vercel instance, and migrates and seeds it on first boot. With no database at all, each instance builds its own SQLite demo on start, and a signed cookie carries each visitor's own bookings and cancellations between instances.
- **Interactive without a framework.** A treatment explorer, a before/after slider, auto-playing reviews, a gallery viewer, a searchable FAQ and filters, all in plain JavaScript on top of pages that work without it. Motion switches off for visitors who prefer reduced motion.
- **Tested.** 153 automated tests cover scheduling rules, the booking flow, the dashboard, the photos and the demo data.

## Demo access

On the deployed site, open `/accounts/login/` and choose **Continue as demo receptionist**. Or sign in as `demo` with password `demo12345`. Visitors can try everything. Their changes stay until someone chooses **Reset demo data**.
