"""Public website: marketing pages, online booking and "manage my booking"."""

from datetime import timedelta
from datetime import timezone as dt_timezone

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.html import format_html
from django.views.decorators.http import require_GET, require_http_methods

from .. import carry, scheduling
from ..forms import BookingForm, ManageBookingForm, find_slot
from ..models import Appointment, Dentist, Patient, Service
from ..photos import CATEGORY_PHOTOS, LICENSE_URL, PHOTOS, STUDIO
from ..templatetags.clinic_tags import price_label

SESSION_BOOKINGS = "my_bookings"

TESTIMONIALS = [
    {
        "quote": "I used to dread the dentist. Dr. Okafor explained every step and I honestly "
                 "enjoyed my clean. Booking online took a minute.",
        "name": "Sarah M.",
        "detail": "Check-up & Clean",
    },
    {
        "quote": "My son asks when he can go back to see Dr. Tan. That says everything.",
        "name": "Ravi P.",
        "detail": "Kids' Dental Visit",
    },
    {
        "quote": "Cracked a tooth on a Saturday morning and was seen before lunch. Calm, kind and quick.",
        "name": "Elena K.",
        "detail": "Emergency Appointment",
    },
    {
        "quote": "The digital scan for my crown took two minutes. No goop, no gagging, and the crown "
                 "fitted first time.",
        "name": "Tomás H.",
        "detail": "Dental Crowns",
    },
    {
        "quote": "I saw a 3D preview of my teeth before I committed to aligners. Nobody pushed me, and "
                 "I left with a clear plan and a clear price.",
        "name": "Aisha R.",
        "detail": "Clear Aligner Consultation",
    },
    {
        "quote": "I'm a nervous patient. They agreed a hand signal for a break before we started, and "
                 "I only needed it once.",
        "name": "Jonas W.",
        "detail": "Tooth-Colored Fillings",
    },
]

FEATURES = [
    ("calendar-check", "Book in a minute", "Live availability for every dentist, with instant online booking."),
    ("shield-check", "Gentle by design", "Numbing gel, noise-cancelling headphones and no rushed appointments."),
    ("zap", "Same-day emergencies", "We keep time free every day for toothache and broken teeth."),
    ("heart", "Care for all ages", "From first baby teeth to implants, the whole family in one place."),
]


def _remember_booking(request, reference: str) -> None:
    refs = [r for r in request.session.get(SESSION_BOOKINGS, []) if r != reference]
    request.session[SESSION_BOOKINGS] = [reference, *refs][:10]


def _knows_booking(request, reference: str) -> bool:
    return reference in request.session.get(SESSION_BOOKINGS, [])


def _open_days(count: int | None = None):
    count = count or settings.ONLINE_BOOKING_HORIZON_DAYS + 1
    today = timezone.localdate()
    days = []
    for offset in range(count):
        day = today + timedelta(days=offset)
        days.append({"date": day, "open": scheduling.is_open(day), "is_today": offset == 0})
    return days


def _next_openings(service: Service | None, limit: int = 4):
    """Soonest bookable slots for the hero card (live data)."""
    if service is None:
        return None, []
    today = timezone.localdate()
    for offset in range(0, 14):
        day = today + timedelta(days=offset)
        slots = scheduling.available_slots(service, day, earliest=scheduling.online_earliest(day))
        if slots:
            step = max(1, len(slots) // limit)
            return day, slots[::step][:limit]
    return None, []


def _treatment_groups(services):
    """Active services grouped by category, in category order, each with a photo and intro."""
    groups = []
    for key, label in Service.Category.choices:
        items = [s for s in services if s.category == key]
        if items:
            photo, intro = CATEGORY_PHOTOS.get(key, ("hero", ""))
            groups.append(
                {
                    "key": key,
                    "label": label,
                    "icon": Service.CATEGORY_ICONS.get(key, "tooth"),
                    "photo": photo,
                    "intro": intro,
                    "services": items,
                }
            )
    return groups


def _dentist_status(dentist, now):
    """("in" | "later" | "off", label) for a dentist at ``now``, in clinic time."""
    today, minutes = now.date(), now.hour * 60 + now.minute
    days = dentist.working_days_list
    start, end = scheduling.to_minutes(dentist.start_time), scheduling.to_minutes(dentist.end_time)
    if today.weekday() in days and scheduling.is_open(today):
        if minutes < start:
            return "later", f"In today from {scheduling.time_label(start)}"
        if minutes < end:
            return "in", f"In today until {scheduling.time_label(end)}"
    for offset in range(1, 8):
        day = today + timedelta(days=offset)
        if day.weekday() in days and scheduling.is_open(day):
            return "off", "Back tomorrow" if offset == 1 else f"Back on {scheduling.WEEKDAY_NAMES[day.weekday()]}"
    return "off", "Not scheduled"


def _team(dentists, now):
    return [{"dentist": d, "status": _dentist_status(d, now)} for d in dentists]


def _duration_words(minutes: int) -> str:
    if minutes % 60:
        return f"{minutes} minutes"
    hours = minutes // 60
    return "an hour" if hours == 1 else f"{hours} hours"


def _faqs():
    phone = settings.CLINIC["phone"]
    faqs = [
        (
            "How do I book an appointment?",
            format_html(
                'Choose a treatment, a dentist (or no preference) and a free time on the <a href="{}">booking '
                "page</a>. It takes about a minute and you don't need an account. Our front desk confirms "
                "online bookings during opening hours.",
                reverse("clinic:book"),
            ),
        ),
        (
            "How far ahead can I book online?",
            format_html(
                "Up to {} days ahead. The first online times start {} from now. For anything sooner, call us "
                "on {}.",
                settings.ONLINE_BOOKING_HORIZON_DAYS,
                _duration_words(settings.ONLINE_BOOKING_LEAD_MINUTES),
                phone,
            ),
        ),
        (
            "Can I cancel or move my booking?",
            format_html(
                'Yes. Open <a href="{}">Manage booking</a> with your booking reference and e-mail to cancel '
                "online, free of charge, up to {} before your appointment. To move it to another time, call "
                "us on {}.",
                reverse("clinic:manage_booking"),
                _duration_words(settings.ONLINE_CANCEL_CUTOFF_HOURS * 60),
                phone,
            ),
        ),
        (
            "Do you see dental emergencies?",
            format_html(
                "Yes. We keep time free every day for toothache, swelling and broken teeth. Book an emergency "
                "appointment online or call {} and we'll fit you in.",
                phone,
            ),
        ),
        (
            "I get nervous at the dentist. Can you help?",
            "Tell us in the notes when you book. We use numbing gel and noise-cancelling headphones, book "
            "longer appointments and explain each step before we start. You can raise a hand to pause at "
            "any time.",
        ),
        (
            "Do you treat children?",
            "Yes. Our pediatric dentist sees children under 14 in short, playful visits, and parents are "
            "always welcome in the room.",
        ),
        (
            "Do you accept insurance?",
            "Most insurance plans are welcome. Bring your insurance details to your first visit and we'll "
            "check your cover before any treatment starts. You pay at the clinic after your visit.",
        ),
    ]
    if settings.DEMO_MODE:
        faqs.append(
            (
                "Is Ivory & Oak a real clinic?",
                format_html(
                    "No. It's a fictional clinic, built as a Django portfolio project. Bookings made here are "
                    'test data and the demo resets regularly. <a href="{}">Open the staff dashboard</a> to '
                    "see how the front desk handles them.",
                    reverse("clinic:login"),
                ),
            )
        )
    return faqs


def _plural(count: int, word: str) -> str:
    return word if count == 1 else word + "s"


def home(request):
    services = list(Service.objects.filter(is_active=True))
    dentists = list(Dentist.objects.filter(is_active=True).prefetch_related("services"))
    checkup = next((s for s in services if s.slug == "check-up-clean"), services[0] if services else None)
    opening_day, openings = _next_openings(checkup)
    now = timezone.localtime()
    open_days = sum(1 for hours in settings.CLINIC_OPENING_HOURS.values() if hours)
    years = sum(d.years_experience or 0 for d in dentists)
    stats = [
        (len(services), _plural(len(services), "treatment") + " under one roof"),
        (len(dentists), _plural(len(dentists), "dentist") + ", each with a speciality"),
        (years, _plural(years, "year") + " of combined experience"),
        (open_days, _plural(open_days, "day") + " open every week"),
    ]
    return render(
        request,
        "site/home.html",
        {
            "service_count": len(services),
            "treatment_groups": _treatment_groups(services),
            "whitening": next((s for s in services if s.slug == "teeth-whitening"), None),
            "team": _team(dentists, now),
            "dentists": dentists,
            "stats": stats,
            "testimonials": TESTIMONIALS,
            "features": FEATURES,
            "faqs": _faqs(),
            "studio": STUDIO,
            "hero_service": checkup,
            "today": now.date(),
            "opening_day": opening_day,
            "openings": openings,
            "opening_rows": scheduling.opening_rows(now.date()),
            "open_status": scheduling.open_status(now),
            "clinic_clock": {
                "timeZone": settings.TIME_ZONE,
                "hours": {str(day): hours for day, hours in settings.CLINIC_OPENING_HOURS.items()},
            },
        },
    )


def services(request):
    items = list(Service.objects.filter(is_active=True).prefetch_related("dentists"))
    return render(request, "site/services.html", {"groups": _treatment_groups(items), "service_count": len(items)})


def team(request):
    dentists = list(Dentist.objects.filter(is_active=True).prefetch_related("services"))
    now = timezone.localtime()
    hours = settings.CLINIC_OPENING_HOURS
    days = [
        {"index": i, "name": name, "short": name[:3], "open": bool(hours.get(i))}
        for i, name in enumerate(scheduling.WEEKDAY_NAMES)
    ]
    # Start on today, or on the next day the clinic opens.
    selected = next(((now.weekday() + n) % 7 for n in range(7) if hours.get((now.weekday() + n) % 7)), 0)
    return render(
        request,
        "site/team.html",
        {"team": _team(dentists, now), "days": days, "selected_day": selected, "today_index": now.weekday()},
    )


def credits(request):
    return render(request, "site/credits.html", {"photos": PHOTOS.values(), "license_url": LICENSE_URL})


# ---------------------------------------------------------------------------
# Online booking
# ---------------------------------------------------------------------------


@require_http_methods(["GET", "POST"])
def book(request):
    services_qs = list(Service.objects.filter(is_active=True).prefetch_related("dentists"))
    dentists_qs = list(Dentist.objects.filter(is_active=True).prefetch_related("services"))

    if request.method == "POST":
        form = BookingForm(request.POST)
        if form.is_valid():
            appointment = create_online_booking(form.cleaned_data)
            if appointment is None:
                form.add_error("time", "Sorry, someone just booked that time. Please choose another.")
            else:
                _remember_booking(request, appointment.reference)
                carry.remember(request, appointment)
                return redirect("clinic:booking_confirmed", reference=appointment.reference)
    else:
        initial = {}
        service_key = request.GET.get("service", "")
        service = next(
            (s for s in services_qs if s.slug == service_key or str(s.pk) == service_key), None
        )
        if service:
            initial["service"] = service.pk
        dentist_key = request.GET.get("dentist", "")
        if any(str(d.pk) == dentist_key for d in dentists_qs):
            initial["dentist"] = dentist_key
        if parse_date(request.GET.get("date", "") or ""):
            initial["date"] = request.GET["date"]
        if request.GET.get("time"):
            initial["time"] = request.GET["time"]
        form = BookingForm(initial=initial)

    service_data = [
        {
            "id": s.pk,
            "name": s.name,
            "duration": s.duration_minutes,
            "price": price_label(s),
            "dentists": [d.pk for d in s.dentists.all() if d.is_active],
        }
        for s in services_qs
    ]
    dentist_data = [
        {
            "id": d.pk,
            "name": d.full_name,
            "title": d.title,
            "days": d.working_days_list,
            "services": [s.pk for s in d.services.all()],
        }
        for d in dentists_qs
    ]
    categories = {}
    for s in services_qs:
        categories.setdefault(s.get_category_display(), []).append(s)

    selected = {
        key: str(form[key].value() or "") for key in ("service", "dentist", "date", "time")
    }
    return render(
        request,
        "site/book.html",
        {
            "form": form,
            "categories": categories,
            "services": services_qs,
            "dentists": dentists_qs,
            "days": _open_days(),
            "service_data": service_data,
            "dentist_data": dentist_data,
            "selected": selected,
        },
    )


def create_online_booking(data) -> Appointment | None:
    """Create the patient (if new) and a pending appointment, re-checking the slot."""
    service, day, at, dentist = data["service"], data["date"], data["time"], data.get("dentist")
    with transaction.atomic():
        # Lock the dentist rows (Postgres) so two visitors cannot take the same slot.
        candidate_ids = [dentist.pk] if dentist else data.get("slot_dentists", [])
        list(Dentist.objects.select_for_update().filter(pk__in=candidate_ids))
        slot = find_slot(service, day, at, dentist)
        if slot is None:
            return None
        dentist_id = dentist.pk if dentist else scheduling.pick_dentist(slot["dentists"], day)

        patient = Patient.objects.filter(
            email__iexact=data["email"],
            first_name__iexact=data["first_name"].strip(),
            last_name__iexact=data["last_name"].strip(),
            is_archived=False,
        ).first()
        if patient is None:
            patient = Patient.objects.create(
                first_name=data["first_name"].strip(),
                last_name=data["last_name"].strip(),
                email=data["email"],
                phone=data["phone"].strip(),
                date_of_birth=data.get("date_of_birth"),
                source=Patient.Source.ONLINE,
            )
        else:
            changed = []
            if data["phone"].strip() and patient.phone != data["phone"].strip():
                patient.phone = data["phone"].strip()
                changed.append("phone")
            if data.get("date_of_birth") and not patient.date_of_birth:
                patient.date_of_birth = data["date_of_birth"]
                changed.append("date_of_birth")
            if changed:
                patient.save(update_fields=[*changed, "updated_at"])

        return Appointment.objects.create(
            patient=patient,
            dentist_id=dentist_id,
            service=service,
            date=day,
            start_time=at,
            status=Appointment.Status.PENDING,
            channel=Appointment.Channel.ONLINE,
            reason=data.get("notes", ""),
            status_changed_at=timezone.now(),
        )


@require_GET
def booking_slots(request):
    """JSON list of free start times for the booking wizard."""
    try:
        service = Service.objects.get(pk=int(request.GET.get("service", "")), is_active=True)
    except (ValueError, Service.DoesNotExist):
        return HttpResponseBadRequest("Unknown service")
    day = parse_date(request.GET.get("date", "") or "")
    if day is None:
        return HttpResponseBadRequest("Invalid date")
    dentist = None
    dentist_key = request.GET.get("dentist", "any")
    if dentist_key not in ("", "any"):
        try:
            dentist = Dentist.objects.get(pk=int(dentist_key), is_active=True)
        except (ValueError, Dentist.DoesNotExist):
            return HttpResponseBadRequest("Unknown dentist")

    slots = scheduling.available_slots(service, day, dentist, earliest=scheduling.online_earliest(day))
    payload = {
        "date": day.isoformat(),
        "label": f"{day:%A}, {day.day} {day:%B}",
        "open": scheduling.is_open(day),
        "slots": slots,
        "next_available": None,
    }
    if not slots:
        next_day = scheduling.next_available_day(service, day, dentist)
        if next_day:
            payload["next_available"] = {
                "date": next_day.isoformat(),
                "label": f"{next_day:%a}, {next_day.day} {next_day:%b}",
            }
    return JsonResponse(payload)


def booking_confirmed(request, reference):
    if not _knows_booking(request, reference):
        messages.info(request, "Enter your booking reference and e-mail to view your booking.")
        return redirect("clinic:manage_booking")
    appointment = get_object_or_404(
        Appointment.objects.select_related("patient", "dentist", "service"), reference=reference
    )
    return render(request, "site/booking_confirmed.html", {"appointment": appointment})


def _ics_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def booking_ics(request, reference):
    if not _knows_booking(request, reference):
        raise Http404
    appt = get_object_or_404(Appointment.objects.select_related("dentist", "service"), reference=reference)
    fmt = "%Y%m%dT%H%M%SZ"
    utc = dt_timezone.utc
    clinic = settings.CLINIC
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Ivory & Oak Dental//Online booking//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{appt.reference}@ivoryoak.example",
        f"DTSTAMP:{timezone.now().astimezone(utc):{fmt}}",
        f"DTSTART:{appt.start_at.astimezone(utc):{fmt}}",
        f"DTEND:{appt.end_at.astimezone(utc):{fmt}}",
        f"SUMMARY:{_ics_escape(appt.service.name + ' · ' + clinic['name'])}",
        "DESCRIPTION:"
        + _ics_escape(f"With {appt.dentist.full_name}. Booking reference {appt.reference}. Call {clinic['phone']} to change it."),
        f"LOCATION:{_ics_escape(clinic['address_line1'] + ', ' + clinic['address_line2'])}",
        f"STATUS:{'CANCELLED' if appt.status == 'cancelled' else 'CONFIRMED'}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    response = HttpResponse("\r\n".join(lines) + "\r\n", content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{appt.reference}.ics"'
    return response


@require_http_methods(["GET", "POST"])
def manage_booking(request):
    form = ManageBookingForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        appointment = Appointment.objects.filter(
            reference=form.cleaned_data["reference"],
            patient__email__iexact=form.cleaned_data["email"],
        ).first()
        if appointment:
            _remember_booking(request, appointment.reference)
            return redirect("clinic:manage_booking_detail", reference=appointment.reference)
        form.add_error(None, "We couldn't find a booking with that reference and e-mail.")
    recent = Appointment.objects.filter(
        reference__in=request.session.get(SESSION_BOOKINGS, [])
    ).select_related("service")[:5]
    return render(request, "site/manage_booking.html", {"form": form, "recent": recent})


@require_http_methods(["GET", "POST"])
def manage_booking_detail(request, reference):
    if not _knows_booking(request, reference):
        return redirect("clinic:manage_booking")
    appointment = get_object_or_404(
        Appointment.objects.select_related("patient", "dentist", "service"), reference=reference
    )
    if request.method == "POST" and request.POST.get("action") == "cancel":
        if appointment.can_cancel_online:
            appointment.set_status(Appointment.Status.CANCELLED)
            appointment.save(update_fields=["status", "status_changed_at", "updated_at"])
            carry.remember(request, appointment)
            messages.success(request, "Your appointment has been cancelled. We hope to see you soon.")
        else:
            messages.error(
                request,
                f"This appointment can't be cancelled online. Please call us on {settings.CLINIC['phone']}.",
            )
        return redirect("clinic:manage_booking_detail", reference=reference)
    return render(request, "site/manage_booking_detail.html", {"appointment": appointment})
