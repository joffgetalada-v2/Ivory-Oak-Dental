"""Demo data: services, dentists, patients and a realistic appointment book.

Dates are generated around "today" so the dashboard always looks alive.
Everything here is fictional; e-mail addresses use the reserved example.com
domain and phone numbers use the 555-01xx range reserved for fiction.

The diary for each calendar date depends on that date alone, never on the day
the data was seeded. Without a shared database every Vercel instance seeds its
own copy, and the copies must agree on which times are free.
"""

from __future__ import annotations

import random
from collections import defaultdict
from itertools import accumulate
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from .models import REFERENCE_ALPHABET, Appointment, Dentist, Patient, Service
from .scheduling import from_minutes, working_windows

# make_password("demo12345", salt="ivoryoakdemo2026"): a fixed hash keeps the demo
# login valid across serverless instances that each seed their own database.
DEMO_PASSWORD_HASH = "pbkdf2_sha256$1000000$ivoryoakdemo2026$xM7BjYC3cUnrYkHfPUErwrXS6m84BR8YesMJ9QEDToE="

SERVICES = [
    # name, category, summary, description, minutes, price, from?
    (
        "Check-up & Clean", "preventive",
        "A thorough exam, scale and polish, and a plan for keeping your smile healthy.",
        "Your regular visit: a full examination, digital X-rays when needed, a professional scale and "
        "polish, and personal advice for caring for your teeth at home.",
        45, "120", False,
    ),
    (
        "Deep Cleaning", "preventive",
        "Scaling and root planing that treats gum disease and helps stop it coming back.",
        "A gentle, numbed deep clean below the gum line for patients with gum inflammation or "
        "periodontal pockets, followed by a tailored maintenance plan.",
        60, "280", False,
    ),
    (
        "Tooth-Colored Fillings", "restorative",
        "Natural-looking composite fillings that repair decay and chips in one visit.",
        "We remove decay and rebuild the tooth with durable, tooth-colored composite that blends in "
        "with your smile. Most fillings take under an hour.",
        45, "160", True,
    ),
    (
        "Root Canal Treatment", "restorative",
        "Relieve tooth pain and save your natural tooth with modern, gentle endodontics.",
        "Using rotary instruments and a dental microscope, we clean and seal the inside of the tooth "
        "so you can keep it for years to come.",
        90, "890", True,
    ),
    (
        "Dental Crowns", "restorative",
        "Custom porcelain crowns that protect and restore cracked or worn teeth.",
        "A precisely fitted porcelain crown restores strength and appearance. We scan your tooth "
        "digitally, so there are no messy impressions.",
        60, "1050", True,
    ),
    (
        "Teeth Whitening", "cosmetic",
        "In-chair whitening for a noticeably brighter smile in about an hour.",
        "Professional whitening with gum protection and a desensitizing finish, plus a take-home "
        "touch-up kit to keep your results bright.",
        60, "350", False,
    ),
    (
        "Veneer Consultation", "cosmetic",
        "Plan your smile makeover with a digital preview of porcelain veneers.",
        "We photograph and scan your smile, talk through what you would like to change and show you a "
        "digital mock-up before any treatment begins.",
        45, "75", False,
    ),
    (
        "Clear Aligner Consultation", "orthodontics",
        "Find out if clear aligners are right for you, with a 3D scan and treatment plan.",
        "A relaxed consultation with our orthodontist, including a 3D scan and a simulation of how "
        "your teeth could move.",
        30, "0", False,
    ),
    (
        "Braces Adjustment", "orthodontics",
        "Regular check-ins that keep your orthodontic treatment on track.",
        "Wire changes, aligner checks and progress reviews for patients in active orthodontic "
        "treatment.",
        30, "90", False,
    ),
    (
        "Wisdom Tooth Removal", "surgery",
        "Comfortable removal of impacted or painful wisdom teeth.",
        "Assessment with 3D imaging, local anesthetic or sedation options and clear after-care so "
        "recovery is as smooth as possible.",
        60, "320", True,
    ),
    (
        "Implant Consultation", "surgery",
        "Assess bone health and plan a permanent replacement for missing teeth.",
        "We review your medical history, take a 3D scan and walk you through implant options, "
        "timelines and costs.",
        30, "95", False,
    ),
    (
        "Kids' Dental Visit", "pediatric",
        "A fun, gentle check-up and clean for children under 14.",
        "Short, positive visits with lots of explanation, fluoride varnish and a sticker at the end. "
        "Parents are always welcome in the room.",
        30, "85", False,
    ),
    (
        "Emergency Appointment", "emergency",
        "Same-day care for toothache, swelling or a broken tooth.",
        "Call us or book online for the next available emergency slot. We relieve pain first, then "
        "plan any follow-up treatment.",
        30, "150", False,
    ),
]

DENTISTS = [
    {
        "first_name": "Amara", "last_name": "Okafor", "credentials": "DDS",
        "title": "General & Cosmetic Dentist", "color": "#2F6F5E", "working_days": "0,1,2,3,4",
        "start_time": time(9, 0), "end_time": time(17, 0), "years_experience": 12,
        "bio": "Amara believes great dentistry should feel unhurried. She leads our general and cosmetic "
               "care, from routine check-ups to complete smile makeovers.",
        "services": ["Check-up & Clean", "Deep Cleaning", "Tooth-Colored Fillings", "Dental Crowns",
                     "Teeth Whitening", "Veneer Consultation", "Emergency Appointment"],
    },
    {
        "first_name": "Lucas", "last_name": "Bennett", "credentials": "DMD, MS",
        "title": "Orthodontist", "color": "#B7834D", "working_days": "1,2,3,4,5",
        "start_time": time(9, 0), "end_time": time(17, 0), "years_experience": 9,
        "bio": "Lucas has straightened thousands of smiles with braces and clear aligners, and loves "
               "seeing a patient's confidence grow from one visit to the next.",
        "services": ["Clear Aligner Consultation", "Braces Adjustment", "Check-up & Clean"],
    },
    {
        "first_name": "Mei Lin", "last_name": "Tan", "credentials": "DDS",
        "title": "Pediatric Dentist", "color": "#7A5C99", "working_days": "0,2,4,5",
        "start_time": time(9, 0), "end_time": time(17, 0), "years_experience": 7,
        "bio": "Mei Lin makes first visits fun. Her calm, playful approach helps children build healthy "
               "habits and a relaxed attitude to the dentist.",
        "services": ["Kids' Dental Visit", "Check-up & Clean", "Tooth-Colored Fillings"],
    },
    {
        "first_name": "Daniel", "last_name": "Reyes", "credentials": "DDS, MSD",
        "title": "Oral Surgeon & Endodontist", "color": "#3D6FA8", "working_days": "0,1,2,3",
        "start_time": time(10, 0), "end_time": time(18, 0), "years_experience": 15,
        "bio": "Daniel focuses on root canal treatment, extractions and implant planning, pairing precise "
               "technique with a famously gentle chair-side manner.",
        "services": ["Root Canal Treatment", "Wisdom Tooth Removal", "Implant Consultation",
                     "Emergency Appointment", "Deep Cleaning", "Tooth-Colored Fillings"],
    },
]

FIRST_NAMES = [
    ("Olivia", "female"), ("Liam", "male"), ("Priya", "female"), ("Minh", "male"), ("Hana", "female"),
    ("Marcus", "male"), ("Sofia", "female"), ("Wei", "male"), ("Grace", "female"), ("Ethan", "male"),
    ("Chloe", "female"), ("Mateo", "male"), ("Ava", "female"), ("Noah", "male"), ("Isla", "female"),
    ("Kenji", "male"), ("Amelia", "female"), ("Omar", "male"), ("Zoe", "female"), ("Henry", "male"),
    ("Yuna", "female"), ("Diego", "male"), ("Harper", "female"), ("Samuel", "male"), ("Leah", "female"),
    ("Arjun", "male"), ("Nadia", "female"), ("Jack", "male"), ("Emily", "female"), ("Lucas", "male"),
    ("Fatima", "female"), ("Oscar", "male"), ("Ruby", "female"), ("Daniel", "male"), ("Mia", "female"),
    ("Aiden", "male"), ("Ella", "female"), ("Theo", "male"), ("Lily", "female"), ("Caleb", "male"),
    ("Aaliyah", "female"), ("Felix", "male"), ("Camila", "female"), ("Jonah", "male"), ("Maya", "female"),
    ("Riley", "nonbinary"), ("Sam", "undisclosed"), ("Elena", "female"), ("Tariq", "male"), ("Ines", "female"),
    ("Hugo", "male"), ("Freya", "female"), ("Rohan", "male"), ("Mila", "female"), ("Kai", "nonbinary"),
    ("Nora", "female"), ("Leo", "male"), ("Aisha", "female"), ("Ben", "male"), ("Clara", "female"),
]
LAST_NAMES = [
    "Thompson", "Garcia", "Patel", "Nguyen", "Kim", "Johnson", "Martinez", "Chen", "Williams", "Brown",
    "Davis", "Rodriguez", "Wilson", "Anderson", "Taylor", "Sato", "Moore", "Khan", "Jackson", "Martin",
    "Lee", "Perez", "White", "Harris", "Clark", "Mehta", "Ali", "Robinson", "Walker", "Young", "Rahman",
    "King", "Wright", "Scott", "Torres", "Hill", "Green", "Adams", "Baker", "Nelson", "Carter", "Mitchell",
    "Ramos", "Hughes", "Foster", "Murphy", "Rivera", "Costa", "Novak", "Fischer", "Okoro", "Silva",
    "Larsen", "Dubois", "Haddad", "Ivanova", "Moreau", "Tanaka", "Schmidt", "O'Connor",
]
DAYS_BACK = 35
PATIENT_COUNT = 360
CHILD_SHARE = 0.13
# Visits are shared out in fortnight blocks fixed to the calendar: a patient has at most
# one visit in each block. The first block starts on Monday 1 January 0001 (ordinal 1).
BLOCK_DAYS = 14

STREETS = ["Maple Avenue", "Harbor Street", "Cedar Court", "Linden Way", "Bay View Road", "Elm Street",
           "Orchard Lane", "Juniper Drive", "Willow Lane", "Birch Terrace", "Seacliff Road", "Hawthorn Place"]
SUBURBS = ["Harbor District", "Northside", "Westgate", "Old Town", "Riverbend", "Hillcrest"]
INSURERS = ["BrightCover Health", "Meridian Dental Plan", "Northstar Mutual", "Evergreen Assurance",
            "Bluewave Health"]
ALLERGIES = ["Penicillin", "Latex", "Ibuprofen", "Codeine", "Lidocaine (mild reaction)"]
MEDICAL_NOTES = [
    "Type 2 diabetes. Check blood sugar before longer procedures.",
    "Anxious patient. Prefers morning appointments and a quick walkthrough before treatment.",
    "Takes blood thinners (warfarin). Confirm INR before extractions.",
    "Mild asthma. Brings an inhaler to appointments.",
    "Pregnant (second trimester). Avoid X-rays unless essential.",
    "High blood pressure, well controlled with medication.",
    "Sensitive gag reflex. Use smaller sensor for X-rays.",
]
REASONS = {
    "preventive": ["Routine six-month check-up.", "Bleeding gums when brushing.", "Due for a clean.",
                   "New patient, first check-up.", "Some tartar build-up on lower front teeth."],
    "restorative": ["Sensitivity on lower left molar.", "Chipped front tooth.", "Old filling feels rough.",
                    "Throbbing pain upper right side.", "Follow-up from last visit's X-rays."],
    "cosmetic": ["Wedding in two months, want a brighter smile.", "Coffee stains.",
                 "Interested in veneers for front teeth."],
    "orthodontics": ["Monthly adjustment.", "Crowding on the bottom teeth.", "Interested in clear aligners.",
                     "Wire is poking the cheek."],
    "surgery": ["Wisdom tooth pain, lower right.", "Missing molar, asking about implants.",
                "Referred for extraction assessment."],
    "pediatric": ["First dental visit.", "Six-month kids check-up.", "Brushing coaching for a 6-year-old.",
                  "Wobbly tooth that won't come out."],
    "emergency": ["Broken tooth while eating.", "Swelling near back tooth.", "Severe toothache since last night."],
}
INTERNAL_NOTES = [
    "Prefers numbing gel before injections.",
    "Send X-rays to Dr. Reyes for review.",
    "Recall in 6 months.",
    "Insurance pre-approval received.",
    "Paid in full at reception.",
    "Running 5 minutes late, called ahead.",
]


# Share of each dentist's working time that is booked, by weekday (0 = Monday).
WEEKDAY_FILL = {0: 0.66, 1: 0.58, 2: 0.6, 3: 0.56, 4: 0.62, 5: 0.7, 6: 0.0}


def _days_ahead() -> int:
    """How far the diary runs: a week past the online booking horizon.

    An instance that stays up for a few days, or a refresh that is late, then still shows a
    filled diary on the furthest days patients can book.
    """
    return settings.ONLINE_BOOKING_HORIZON_DAYS + 7


def fill_rate(day: date) -> float:
    """How full the diary is on ``day``. It depends on the date alone, see the module notes."""
    return WEEKDAY_FILL[day.weekday()]


def _rng(*parts) -> random.Random:
    """A random stream fixed by ``parts`` (string seeds hash the same in every process)."""
    return random.Random(":".join(str(part) for part in parts))


def _pick_patient(rng: random.Random, pool: list, cum: list, seen_in_block: set, seen_today: set):
    """A patient from ``pool`` with no visit yet in this block, or failing that, none today."""
    for _ in range(12):
        patient = rng.choices(pool, cum_weights=cum)[0]
        if patient.pk not in seen_in_block:
            return patient
    fresh = [p for p in pool if p.pk not in seen_in_block] or [p for p in pool if p.pk not in seen_today]
    return rng.choice(fresh or pool)


def ensure_demo_user():
    User = get_user_model()
    user, created = User.objects.get_or_create(
        username=settings.DEMO_USERNAME,
        defaults={"first_name": "Jamie", "last_name": "Rivera", "email": "frontdesk@ivoryoak.example"},
    )
    if created or user.password != DEMO_PASSWORD_HASH or not user.is_active:
        user.password = DEMO_PASSWORD_HASH
        user.is_active = True
        user.save()
    return user


def _aware(day: date, at: time) -> datetime:
    return timezone.make_aware(datetime.combine(day, at))


def _demo_appointment(arng, patient, dentist, service, day, t, now, demo_user, references) -> Appointment:
    """One diary entry. Every random draw comes first, so the clock cannot shift the stream."""
    duration = service.duration_minutes
    channel = arng.choices(["online", "phone", "front_desk", "walk_in"], weights=[45, 35, 12, 8])[0]
    u_cancel, u_no_show, u_pending = arng.random(), arng.random(), arng.random()
    lead_days, lead_hours = arng.randint(1, 21), arng.randint(0, 9)
    pending_minutes = arng.randint(20, 2 * 24 * 60)
    recent_minutes, recent_days = arng.randint(5, 600), arng.randint(0, 14)
    reason = arng.choice(REASONS[service.category]) if arng.random() < 0.65 else ""
    internal_notes = arng.choice(INTERNAL_NOTES) if arng.random() < 0.15 else ""
    reference = ""
    while not reference or reference in references:
        reference = "IO-" + "".join(arng.choice(REFERENCE_ALPHABET) for _ in range(6))
    references.add(reference)

    today = now.date()
    if channel == "walk_in" and day > today:
        channel = "phone"
    start, end = from_minutes(t), from_minutes(t + duration)
    start_at, end_at = _aware(day, start), _aware(day, end)
    if u_cancel < 0.06:
        status = "cancelled"
    elif end_at <= now:
        status = "no_show" if u_no_show < 0.05 else "completed"
    elif start_at <= now:
        status = "checked_in"
    elif channel == "online" and u_pending < 0.22:
        # Only online requests wait for the front desk to confirm them.
        status = "pending"
    else:
        status = "confirmed"

    if day < today:
        created_at = start_at - timedelta(days=lead_days, hours=lead_hours)
    elif status == "pending":
        created_at = now - timedelta(minutes=pending_minutes)
    else:
        created_at = min(now - timedelta(minutes=recent_minutes), now - timedelta(days=recent_days))
    return Appointment(
        reference=reference,
        patient=patient,
        dentist=dentist,
        service=service,
        date=day,
        start_time=start,
        end_time=end,
        status=status,
        channel=channel,
        price=service.price,
        reason=reason,
        internal_notes=internal_notes,
        created_by=demo_user if channel in ("front_desk", "phone") else None,
        created_at=created_at,
        # Left empty: only rows nobody has touched have no time here. refresh_demo tells them
        # apart by it, and clinic/carry.py lets a visitor's carried change replace them.
        status_changed_at=None,
    )


def _diary(seed, first, last, now, dentists, pools, demo_user, references) -> list[Appointment]:
    """Unsaved visits for every working day from ``first`` to ``last``."""
    service_weights = {
        "Check-up & Clean": 6, "Kids' Dental Visit": 6, "Braces Adjustment": 6, "Tooth-Colored Fillings": 4,
        "Clear Aligner Consultation": 3, "Deep Cleaning": 2, "Teeth Whitening": 2, "Emergency Appointment": 2,
        "Root Canal Treatment": 2, "Dental Crowns": 1, "Veneer Consultation": 1, "Wisdom Tooth Removal": 2,
        "Implant Consultation": 2,
    }
    dentist_services = {d.pk: list(d.services.filter(is_active=True)) for d in dentists}
    service_cum = {
        pk: list(accumulate(service_weights.get(s.name, 1) for s in offered))
        for pk, offered in dentist_services.items()
    }
    appointments = []

    # Start at the beginning of a block so patients are shared out the same way whatever the
    # first stored day is. Days before ``first`` are worked out but not stored.
    day = first - timedelta(days=(first.toordinal() - 1) % BLOCK_DAYS)
    block_rng, seen_in_block = None, set()
    while day <= last:
        if block_rng is None or (day.toordinal() - 1) % BLOCK_DAYS == 0:
            block_rng, seen_in_block = _rng(seed, "patients", day), set()
        seen_today: set[int] = set()
        for dentist in dentists:
            offered = dentist_services[dentist.pk]
            if not offered:
                continue
            slot_rng = _rng(seed, day, dentist.last_name)
            for w_start, w_end in working_windows(dentist, day):
                t = w_start
                while t < w_end:
                    service = slot_rng.choices(offered, cum_weights=service_cum[dentist.pk])[0]
                    booked = slot_rng.random() < fill_rate(day)
                    gap = slot_rng.choice([15, 30, 30, 45])
                    pause = 15 if slot_rng.random() < 0.2 else 0
                    duration = service.duration_minutes
                    if not booked or t + duration > w_end:
                        t += gap
                        continue
                    pool, cum = pools["pediatric" if service.category == "pediatric" else "default"]
                    patient = _pick_patient(block_rng, pool, cum, seen_in_block, seen_today)
                    seen_in_block.add(patient.pk)
                    seen_today.add(patient.pk)
                    if day >= first:
                        appointment = _demo_appointment(
                            _rng(seed, day, dentist.last_name, t), patient, dentist, service, day, t, now,
                            demo_user, references,
                        )
                        appointments.append(appointment)
                    t += duration + pause
        day += timedelta(days=1)
    return appointments


@transaction.atomic
def seed_demo(*, seed: int = 2026, days_back: int = DAYS_BACK, days_ahead: int | None = None) -> dict:
    """Replace all clinic data with a fresh, fictional demo data set."""
    if days_ahead is None:
        days_ahead = _days_ahead()
    rng = random.Random(seed)
    now = timezone.localtime()
    today = now.date()

    Appointment.objects.all().delete()
    Patient.objects.all().delete()
    Dentist.objects.all().delete()
    Service.objects.all().delete()
    demo_user = ensure_demo_user()

    services = {}
    for order, (name, category, summary, description, minutes, price, price_from) in enumerate(SERVICES):
        services[name] = Service.objects.create(
            name=name, category=category, summary=summary, description=description,
            duration_minutes=minutes, price=Decimal(price), price_from=price_from, display_order=order,
        )

    dentists = []
    for data in DENTISTS:
        data = dict(data)
        service_names = data.pop("services")
        dentist = Dentist.objects.create(email=f"{data['first_name'].split()[0].lower()}@ivoryoak.example", **data)
        dentist.services.set([services[name] for name in service_names])
        dentists.append(dentist)
    dentist_by_last = {d.last_name: d for d in dentists}

    # -- patients ------------------------------------------------------------
    people, seen = [], set()
    while len(people) < PATIENT_COUNT:
        first, gender = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        if (first, last) not in seen:
            seen.add((first, last))
            people.append((first, last, gender))

    patients = []
    child_names = set()
    used_phones = set()
    for index, (first, last, gender) in enumerate(people):
        is_child = rng.random() < CHILD_SHARE
        if is_child:
            child_names.add((first, last))
        age = rng.randint(4, 13) if is_child else rng.randint(19, 82)
        dob = today - timedelta(days=age * 365 + rng.randint(0, 364))
        while True:
            area = rng.choice(["415", "628", "650", "510", "408", "925", "707", "831", "209", "559"])
            phone = f"({area}) 555-01{rng.randint(0, 99):02d}"
            if phone not in used_phones:
                used_phones.add(phone)
                break
        if index < 9:  # a few brand-new patients this month
            # One random() draw whatever today's date, so later patients come out the same.
            created = now - timedelta(days=int(rng.random() * today.day), hours=rng.randint(0, 8))
        else:
            created = now - timedelta(days=rng.randint(40, 720), hours=rng.randint(0, 23))
        preferred = None
        if is_child:
            preferred = dentist_by_last["Tan"]
        elif rng.random() < 0.45:
            preferred = rng.choice(dentists)
        patients.append(
            Patient(
                first_name=first,
                last_name=last,
                email="" if rng.random() < 0.08 else
                f"{first}.{last}{index}@example.com".lower().replace(" ", "").replace("'", ""),
                phone=phone,
                date_of_birth=dob,
                gender=gender,
                address=f"{rng.randint(4, 980)} {rng.choice(STREETS)}, {rng.choice(SUBURBS)}",
                insurance_provider="" if rng.random() < 0.3 else rng.choice(INSURERS),
                insurance_member_id="" if rng.random() < 0.3 else f"{rng.choice('ABCDEFGHJK')}{rng.randint(1000000, 9999999)}",
                allergies=rng.choice(ALLERGIES) if rng.random() < 0.16 else "",
                medical_notes=rng.choice(MEDICAL_NOTES) if rng.random() < 0.22 else "",
                preferred_dentist=preferred,
                source=rng.choices(
                    [s.value for s in Patient.Source], weights=[40, 30, 12, 18]
                )[0],
                created_at=created,
            )
        )
    patients = Patient.objects.bulk_create(patients)
    # A few archived ("removed") patients show the archive feature.
    for patient in patients[-4:]:
        patient.is_archived = True
        patient.archived_at = now - timedelta(days=rng.randint(10, 60))
        patient.save(update_fields=["is_archived", "archived_at"])

    active = [p for p in patients if not p.is_archived]
    adults = [p for p in active if (p.first_name, p.last_name) not in child_names]
    children = [p for p in active if (p.first_name, p.last_name) in child_names]
    weights = {p.pk: rng.choice([1, 1, 2, 3]) for p in active}

    # -- appointments ----------------------------------------------------------
    pools = {
        "pediatric": (children, list(accumulate(weights[p.pk] for p in children))),
        "default": (adults, list(accumulate(weights[p.pk] for p in adults))),
    }
    first, last = today - timedelta(days=days_back), today + timedelta(days=days_ahead)
    appointments = _diary(seed, first, last, now, dentists, pools, demo_user, set())
    Appointment.objects.bulk_create(appointments, batch_size=500)
    return {
        "services": len(services),
        "dentists": len(dentists),
        "patients": len(patients),
        "appointments": len(appointments),
    }


def _clash(a: Appointment, b: Appointment) -> bool:
    """Whether two visits on one day share the patient, or the dentist at the same time."""
    return a.patient_id == b.patient_id or (
        a.dentist_id == b.dentist_id and a.start_time < b.end_time and b.start_time < a.end_time
    )


@transaction.atomic
def refresh_demo(*, seed: int = 2026) -> dict:
    """Keep a long-lived demo diary current, without undoing anything visitors did.

    Runs every night (see vercel.json). Visits that are over get an outcome, and the days that
    came within reach since the last run are filled for the loader's own dentists and patients.
    A second run on the same day changes nothing.
    """
    now = timezone.localtime()
    today = now.date()
    status = Appointment.Status
    # Rows the loader wrote and nobody has changed since (see _demo_appointment).
    untouched = Appointment.objects.filter(status_changed_at=None)

    over = Appointment.objects.filter(
        date__lt=today, status__in=[status.PENDING, status.CONFIRMED, status.CHECKED_IN]
    )
    missed = [
        pk for pk in over.filter(status_changed_at=None).values_list("pk", flat=True)
        if _rng(seed, "no-show", pk).random() < 0.05
    ]
    no_shows = over.filter(pk__in=missed).update(status=status.NO_SHOW)
    completed = over.update(status=status.COMPLETED)

    adults, children = [], []
    for patient in Patient.objects.filter(is_archived=False, appointments__in=untouched).distinct():
        (children if patient.age is not None and patient.age < 18 else adults).append(patient)
    last = today + timedelta(days=_days_ahead())
    filled_to = untouched.filter(date__lte=last).aggregate(last=Max("date"))["last"]
    added = []
    if filled_to and filled_to < last and adults and children:
        first = max(filled_to, today - timedelta(days=DAYS_BACK)) + timedelta(days=1)
        dentists = Dentist.objects.filter(appointments__in=untouched).distinct()
        pools = {
            "pediatric": (children, range(1, len(children) + 1)),
            "default": (adults, range(1, len(adults) + 1)),
        }
        references = set(Appointment.objects.values_list("reference", flat=True))
        visits = _diary(seed, first, last, now, dentists, pools, ensure_demo_user(), references)
        booked = defaultdict(list)
        for visit in Appointment.objects.filter(date__range=(first, last)):
            booked[visit.date].append(visit)
        added = [new for new in visits if not any(_clash(new, old) for old in booked[new.date])]
        Appointment.objects.bulk_create(added)
    if added and today.day % 3 == 0:
        # About ten patients a month are new, as in the loaded data ("new this month").
        Patient.objects.filter(pk=added[0].patient_id).update(created_at=now - timedelta(hours=9))
    return {"completed": completed, "no_shows": no_shows, "added": len(added)}
