"""Public website: marketing pages, online booking and "manage my booking"."""

from datetime import timedelta
from datetime import timezone as dt_timezone

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_http_methods

from .. import scheduling
from ..forms import BookingForm, ManageBookingForm, find_slot
from ..models import Appointment, Dentist, Patient, Service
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


def home(request):
    services = list(Service.objects.filter(is_active=True))
    dentists = Dentist.objects.filter(is_active=True).prefetch_related("services")
    checkup = next((s for s in services if s.slug == "check-up-clean"), services[0] if services else None)
    opening_day, openings = _next_openings(checkup)
    return render(
        request,
        "public/home.html",
        {
            "services": services[:6],
            "service_count": len(services),
            "dentists": dentists,
            "testimonials": TESTIMONIALS,
            "features": FEATURES,
            "hero_service": checkup,
            "today": timezone.localdate(),
            "opening_day": opening_day,
            "openings": openings,
        },
    )


def services(request):
    items = Service.objects.filter(is_active=True).prefetch_related("dentists")
    groups = {}
    for service in items:
        groups.setdefault(service.get_category_display(), []).append(service)
    return render(request, "public/services.html", {"groups": groups})


def team(request):
    dentists = Dentist.objects.filter(is_active=True).prefetch_related("services")
    return render(request, "public/team.html", {"dentists": dentists})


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
        "public/book.html",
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
    return render(request, "public/booking_confirmed.html", {"appointment": appointment})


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
    return render(request, "public/manage_booking.html", {"form": form, "recent": recent})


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
            messages.success(request, "Your appointment has been cancelled. We hope to see you soon.")
        else:
            messages.error(
                request,
                f"This appointment can't be cancelled online. Please call us on {settings.CLINIC['phone']}.",
            )
        return redirect("clinic:manage_booking_detail", reference=reference)
    return render(request, "public/manage_booking_detail.html", {"appointment": appointment})
