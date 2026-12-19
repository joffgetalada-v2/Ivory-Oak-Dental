"""Carry a visitor's appointment changes from one demo server instance to the next.

On Vercel without ``DATABASE_URL`` every server instance builds its own SQLite copy of the
demo data when it starts (``settings.EPHEMERAL_DEMO_DB``). A booking or a cancellation made on
one instance was unknown to the others, and a new instance started from the demo data alone,
so a patient could cancel a booking and still find the time taken, or find no booking at all.

While the demo runs like that, a signed cookie carries the appointments this browser booked
or changed most recently, each with its latest state. ``CarryBookingsMiddleware`` writes them
into whichever instance serves the request before the view runs. The demo diary itself is the
same on every instance (see ``clinic/demo.py``), so a carried booking always fits.

With a shared database none of this runs. Connect one (see README) to keep every change for
every visitor, including changes to patients and to the clinic setup.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.core import signing
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.utils.dateparse import parse_date, parse_datetime, parse_time

from .models import Appointment, Dentist, Patient, Service

logger = logging.getLogger(__name__)

COOKIE_NAME = "io_carry"
SALT = "clinic.carry"
MAX_AGE = 60 * 60 * 24 * 60  # longer than the online booking horizon
LIMIT = 6
# Browsers ignore cookies over about 4 KB.
COOKIE_BUDGET = 3600
NOTES_LIMIT, INTERNAL_LIMIT = 160, 120
CARRIED_FIELDS = ("status", "channel", "service", "dentist", "date", "start", "end", "notes", "internal")


def enabled() -> bool:
    return settings.DEMO_MODE and settings.EPHEMERAL_DEMO_DB


# ---------------------------------------------------------------------------
# The cookie
# ---------------------------------------------------------------------------


def _when(value):
    try:
        return parse_datetime(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _valid(record) -> bool:
    return (
        isinstance(record, dict)
        and isinstance(record.get("ref"), str)
        and 0 < len(record["ref"]) <= 12
        and _when(record.get("at")) is not None
    )


def encode(records: list[dict]) -> str:
    return signing.dumps(records, salt=SALT, compress=True)


def decode(value: str) -> list[dict]:
    if not value:
        return []
    try:
        records = signing.loads(value, salt=SALT, max_age=MAX_AGE)
    except signing.BadSignature:
        return []
    return [record for record in records if _valid(record)] if isinstance(records, list) else []


def fit(records: list[dict]) -> list[dict]:
    """The newest records that fit in one cookie."""
    records = records[:LIMIT]
    while records and len(encode(records)) > COOKIE_BUDGET:
        records = records[:-1]
    return records


class _Carried:
    def __init__(self, records: list[dict]):
        self.records = records
        self.changed = False

    def replace(self, records: list[dict]) -> None:
        self.records = fit(records)
        self.changed = True


def _carried(request) -> _Carried:
    state = getattr(request, "_carried", None)
    if state is None:
        state = request._carried = _Carried(decode(request.COOKIES.get(COOKIE_NAME, "")))
    return state


def references(request) -> set[str]:
    return {record["ref"] for record in _carried(request).records} if enabled() else set()


# ---------------------------------------------------------------------------
# Recording changes made in this browser
# ---------------------------------------------------------------------------


def _snapshot(appointment: Appointment) -> dict:
    """The appointment's carried fields, in the form the cookie stores them."""
    return {
        "status": appointment.status,
        "channel": appointment.channel,
        "service": appointment.service.slug,
        "dentist": [appointment.dentist.first_name, appointment.dentist.last_name],
        "date": appointment.date.isoformat(),
        "start": appointment.start_time.isoformat(timespec="minutes"),
        "end": appointment.end_time.isoformat(timespec="minutes"),
        "notes": appointment.reason[:NOTES_LIMIT],
        "internal": appointment.internal_notes[:INTERNAL_LIMIT],
    }


def remember(request, appointment: Appointment) -> None:
    """Carry the appointment's current state, after this browser booked or changed it."""
    if not enabled():
        return
    patient = appointment.patient
    record = {
        "ref": appointment.reference,
        "at": timezone.now().isoformat(),
        "made": appointment.created_at.isoformat(),
        "patient": [patient.first_name[:40], patient.last_name[:40], patient.email[:80], patient.phone[:30]],
        **{key: value for key, value in _snapshot(appointment).items() if value != ""},
    }
    state = _carried(request)
    state.replace([record, *(r for r in state.records if r["ref"] != appointment.reference)])


def forget(request, refs) -> None:
    """Carry the deletion of these appointments, so other instances drop them too."""
    refs = set(refs)
    if not (enabled() and refs):
        return
    at = timezone.now().isoformat()
    state = _carried(request)
    tombstones = [{"ref": ref, "at": at, "gone": 1} for ref in sorted(refs)]
    state.replace([*tombstones, *(r for r in state.records if r["ref"] not in refs)])


def clear(request) -> None:
    if enabled():
        _carried(request).replace([])


# ---------------------------------------------------------------------------
# Writing carried changes into this instance's database
# ---------------------------------------------------------------------------


def _wanted(record: dict) -> dict:
    return {key: record.get(key, "") for key in CARRIED_FIELDS}


def _values(record: dict) -> dict | None:
    """Model field values for a carried record, or None if this instance cannot hold it."""
    try:
        first, last = record["dentist"]
        service = Service.objects.filter(slug=record["service"]).first()
        dentist = Dentist.objects.filter(first_name=first, last_name=last).first()
        day, start, end = parse_date(record["date"]), parse_time(record["start"]), parse_time(record["end"])
        status, channel = record["status"], record["channel"]
    except (KeyError, TypeError, ValueError):
        return None
    if None in (service, dentist, day, start, end) or start >= end:
        return None
    if status not in Appointment.Status.values or channel not in Appointment.Channel.values:
        return None
    return {
        "service": service,
        "dentist": dentist,
        "date": day,
        "start_time": start,
        "end_time": end,
        "status": status,
        "channel": channel,
        "reason": str(record.get("notes", "")),
        "internal_notes": str(record.get("internal", "")),
    }


def _patient(record: dict, channel: str) -> Patient | None:
    try:
        first, last, email, phone = (str(value) for value in record["patient"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (first and last):
        return None
    patient = (
        Patient.objects.filter(first_name__iexact=first, last_name__iexact=last, email__iexact=email)
        .order_by("is_archived", "pk")
        .first()
    )
    if patient is None:
        source = Patient.Source.ONLINE if channel == Appointment.Channel.ONLINE else Patient.Source.PHONE
        patient = Patient.objects.create(first_name=first, last_name=last, email=email, phone=phone, source=source)
    return patient


def _write(record: dict, row: Appointment | None, values: dict | None) -> None:
    at = _when(record["at"])
    if values is None:  # a deletion
        row.delete()
        return
    if row is None:
        patient = _patient(record, values["channel"])
        if patient is not None:
            Appointment.objects.create(
                reference=record["ref"],
                patient=patient,
                created_at=_when(record.get("made")) or at,
                status_changed_at=at,
                **values,
            )
        return
    reason, internal = values.pop("reason"), values.pop("internal_notes")
    for field, value in values.items():
        setattr(row, field, value)
    # The cookie holds shortened notes: keep the full text if the short form still matches.
    if row.reason[:NOTES_LIMIT] != reason:
        row.reason = reason
    if row.internal_notes[:INTERNAL_LIMIT] != internal:
        row.internal_notes = internal
    row.status_changed_at = at
    row.save()


def restore(request) -> None:
    """Bring this instance's copy of the carried appointments up to date."""
    if not enabled():
        return
    records = _carried(request).records
    if not records:
        return
    rows = {
        a.reference: a
        for a in Appointment.objects.select_related("service", "dentist").filter(
            reference__in=[record["ref"] for record in records]
        )
    }
    work = []
    for record in reversed(records):  # oldest first
        row = rows.get(record["ref"])
        if row is not None and row.status_changed_at and row.status_changed_at > _when(record["at"]):
            continue  # someone changed it here after this browser did
        if record.get("gone"):
            if row is not None:
                work.append((record, row, None))
            continue
        if row is not None and _snapshot(row) == _wanted(record):
            continue
        values = _values(record)
        if values is not None:
            work.append((record, row, values))
    if not work:
        return
    with transaction.atomic():
        for record, row, values in work:
            try:
                with transaction.atomic():
                    _write(record, row, values)
            except IntegrityError:
                pass  # a parallel request from this browser restored it first


class CarryBookingsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        carrying = enabled()
        if carrying:
            try:
                restore(request)
            except Exception:  # never let the demo's carry-over break a page
                logger.exception("Could not restore carried appointments")
        response = self.get_response(request)
        if not carrying:
            return response
        state = _carried(request)
        if state.changed:
            if state.records:
                response.set_cookie(
                    COOKIE_NAME,
                    encode(state.records),
                    max_age=MAX_AGE,
                    secure=settings.SESSION_COOKIE_SECURE,
                    httponly=True,
                    samesite="Lax",
                )
            else:
                response.delete_cookie(COOKIE_NAME, samesite="Lax")
        if state.records or state.changed:
            patch_vary_headers(response, ("Cookie",))
        return response
