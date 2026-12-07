"""Opening hours, availability and calendar layout.

Times are handled as "minutes since midnight" in the clinic's local time zone,
which keeps the overlap maths simple and readable.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.utils import timezone

from .models import Appointment, Dentist, Service


def to_minutes(value: time) -> int:
    return value.hour * 60 + value.minute


def from_minutes(minutes: int) -> time:
    return time(minutes // 60, minutes % 60)


def parse_hm(value: str) -> int:
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)


def time_label(minutes: int) -> str:
    hour, minute = divmod(minutes, 60)
    suffix = "AM" if hour < 12 else "PM"
    return f"{(hour % 12) or 12}:{minute:02d} {suffix}"


def round_up(minutes: int, step: int) -> int:
    return -(-minutes // step) * step


# ---------------------------------------------------------------------------
# Opening hours
# ---------------------------------------------------------------------------


def opening_window(day: date) -> tuple[int, int] | None:
    hours = settings.CLINIC_OPENING_HOURS.get(day.weekday())
    if not hours:
        return None
    return parse_hm(hours[0]), parse_hm(hours[1])


def is_open(day: date) -> bool:
    return opening_window(day) is not None


WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def opening_rows(today: date | None = None) -> list[dict]:
    """Opening hours grouped into rows of days with the same hours, such as Monday – Friday."""
    today = today or timezone.localdate()
    rows: list[dict] = []
    for weekday in range(7):
        hours = settings.CLINIC_OPENING_HOURS.get(weekday)
        text = f"{time_label(parse_hm(hours[0]))} – {time_label(parse_hm(hours[1]))}" if hours else "Closed"
        if rows and rows[-1]["hours"] == text and rows[-1]["days"][-1] == weekday - 1:
            rows[-1]["days"].append(weekday)
        else:
            rows.append({"hours": text, "days": [weekday]})
    for row in rows:
        first, last = WEEKDAY_NAMES[row["days"][0]], WEEKDAY_NAMES[row["days"][-1]]
        row["label"] = first if first == last else f"{first} – {last}"
        row["is_today"] = today.weekday() in row["days"]
    return rows


def open_status(now: datetime | None = None) -> dict:
    """Whether the clinic is open at ``now`` and when that changes, for the "Open now" label."""
    now = timezone.localtime(now)
    today, minutes = now.date(), now.hour * 60 + now.minute
    window = opening_window(today)
    if window and window[0] <= minutes < window[1]:
        return {"open": True, "text": f"Open now · closes at {time_label(window[1])}"}
    for offset in range(8):
        day = today + timedelta(days=offset)
        window = opening_window(day)
        if not window or (offset == 0 and minutes >= window[0]):
            continue
        when = "today" if offset == 0 else "tomorrow" if offset == 1 else WEEKDAY_NAMES[day.weekday()]
        return {"open": False, "text": f"Closed now · opens {when} at {time_label(window[0])}"}
    return {"open": False, "text": "Closed now"}


def break_windows(day: date) -> list[tuple[int, int]]:
    return [(parse_hm(a), parse_hm(b)) for a, b in settings.CLINIC_BREAKS.get(day.weekday(), [])]


def subtract_intervals(windows, blocks):
    """Remove every ``blocks`` interval from the ``windows`` intervals."""
    result = []
    for start, end in windows:
        pieces = [(start, end)]
        for b_start, b_end in blocks:
            next_pieces = []
            for p_start, p_end in pieces:
                if b_end <= p_start or b_start >= p_end:
                    next_pieces.append((p_start, p_end))
                    continue
                if b_start > p_start:
                    next_pieces.append((p_start, b_start))
                if b_end < p_end:
                    next_pieces.append((b_end, p_end))
            pieces = next_pieces
        result.extend(pieces)
    return [(s, e) for s, e in result if e > s]


def working_windows(dentist: Dentist, day: date) -> list[tuple[int, int]]:
    """Bookable intervals for a dentist on a given day (opening hours minus breaks)."""
    if not dentist.is_active or not dentist.works_on(day):
        return []
    opening = opening_window(day)
    if not opening:
        return []
    start = max(opening[0], to_minutes(dentist.start_time))
    end = min(opening[1], to_minutes(dentist.end_time))
    if end <= start:
        return []
    return subtract_intervals([(start, end)], break_windows(day))


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------


def busy_map(dentist_ids, day: date, exclude_id=None) -> dict[int, list[tuple[int, int]]]:
    qs = Appointment.objects.blocking().filter(dentist_id__in=list(dentist_ids), date=day)
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    busy = defaultdict(list)
    for dentist_id, start, end in qs.values_list("dentist_id", "start_time", "end_time"):
        busy[dentist_id].append((to_minutes(start), to_minutes(end)))
    return busy


def free_starts(windows, busy, duration: int, earliest: int | None = None) -> list[int]:
    step = settings.SLOT_STEP_MINUTES
    starts = []
    for w_start, w_end in windows:
        t = round_up(w_start, step)
        while t + duration <= w_end:
            if (earliest is None or t >= earliest) and not any(
                t < b_end and b_start < t + duration for b_start, b_end in busy
            ):
                starts.append(t)
            t += step
    return starts


def online_earliest(day: date) -> int | None:
    """Earliest start (in minutes) a patient may book online on ``day``.

    Returns ``None`` when the whole day is open, or a value past midnight when
    the day cannot be booked at all (in the past or beyond the horizon).
    """
    now = timezone.localtime()
    today = now.date()
    if day < today or day > today + timedelta(days=settings.ONLINE_BOOKING_HORIZON_DAYS):
        return 24 * 60
    if day == today:
        lead = now.hour * 60 + now.minute + settings.ONLINE_BOOKING_LEAD_MINUTES
        return round_up(lead, settings.SLOT_STEP_MINUTES)
    return None


def available_slots(
    service: Service,
    day: date,
    dentist: Dentist | None = None,
    *,
    exclude_id=None,
    earliest: int | None = None,
) -> list[dict]:
    """Start times that fit ``service`` on ``day``.

    With ``dentist=None`` every active dentist offering the service is checked
    and each slot lists the dentists who are free.
    """
    if dentist is not None:
        dentists = [dentist] if dentist.is_active else []
    else:
        dentists = list(service.dentists.filter(is_active=True))
    if not dentists or not is_open(day):
        return []

    busy = busy_map([d.pk for d in dentists], day, exclude_id=exclude_id)
    slots: dict[int, list[int]] = defaultdict(list)
    for d in dentists:
        windows = working_windows(d, day)
        for start in free_starts(windows, busy.get(d.pk, []), service.duration_minutes, earliest):
            slots[start].append(d.pk)

    return [
        {
            "minutes": start,
            "time": f"{start // 60:02d}:{start % 60:02d}",
            "label": time_label(start),
            "dentists": dentist_ids,
        }
        for start, dentist_ids in sorted(slots.items())
    ]


def next_available_day(service: Service, after: date, dentist: Dentist | None = None, days: int = 30):
    for offset in range(1, days + 1):
        day = after + timedelta(days=offset)
        if available_slots(service, day, dentist, earliest=online_earliest(day)):
            return day
    return None


def pick_dentist(candidate_ids: list[int], day: date) -> int:
    """Choose the least busy dentist for an "any dentist" booking."""
    counts = defaultdict(int)
    for dentist_id in Appointment.objects.blocking().filter(date=day, dentist_id__in=candidate_ids).values_list(
        "dentist_id", flat=True
    ):
        counts[dentist_id] += 1
    return min(candidate_ids, key=lambda pk: (counts[pk], pk))


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def find_conflicts(*, day: date, start: time, end: time, dentist=None, patient=None, exclude_id=None):
    qs = Appointment.objects.blocking().filter(date=day, start_time__lt=end, end_time__gt=start)
    if dentist is not None:
        qs = qs.filter(dentist=dentist)
    if patient is not None:
        qs = qs.filter(patient=patient)
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    return qs.select_related("patient", "dentist")


def check_appointment(
    *,
    dentist: Dentist,
    service: Service,
    day: date,
    start: time,
    end: time | None = None,
    patient=None,
    exclude_id=None,
) -> list[str]:
    """Return human readable problems with a proposed appointment (empty = OK)."""
    errors: list[str] = []
    start_min = to_minutes(start)
    end_min = to_minutes(end) if end else start_min + service.duration_minutes
    if end_min <= start_min or end_min > 24 * 60:
        return ["The appointment must end after it starts, on the same day."]
    end = from_minutes(end_min)

    if not dentist.services.filter(pk=service.pk).exists():
        errors.append(f"{dentist.full_name} does not offer {service.name}.")

    if not is_open(day):
        errors.append(f"The clinic is closed on {day:%A}s.")
    else:
        windows = working_windows(dentist, day)
        if not windows:
            errors.append(f"{dentist.full_name} is not working on {day:%A}, {day:%d %b}.")
        elif not any(w_start <= start_min and end_min <= w_end for w_start, w_end in windows):
            hours = ", ".join(f"{time_label(s)} – {time_label(e)}" for s, e in windows)
            errors.append(f"{dentist.full_name} can be booked {hours} on that day.")

    clash = find_conflicts(day=day, start=start, end=end, dentist=dentist, exclude_id=exclude_id).first()
    if clash:
        errors.append(
            f"{dentist.full_name} is already booked {time_label(to_minutes(clash.start_time))} – "
            f"{time_label(to_minutes(clash.end_time))} ({clash.patient.full_name})."
        )

    if patient is not None and patient.pk:
        own = find_conflicts(day=day, start=start, end=end, patient=patient, exclude_id=exclude_id).first()
        if own:
            errors.append(
                f"{patient.full_name} already has an appointment at "
                f"{time_label(to_minutes(own.start_time))} that day."
            )
    return errors


# ---------------------------------------------------------------------------
# Calendar layout
# ---------------------------------------------------------------------------


def calendar_bounds(days) -> tuple[int, int]:
    """Earliest opening and latest closing time across ``days`` (whole hours)."""
    windows = [w for w in (opening_window(d) for d in days) if w]
    if not windows:
        return 9 * 60, 17 * 60
    start = min(w[0] for w in windows) // 60 * 60
    end = round_up(max(w[1] for w in windows), 60)
    return start, end


def layout_events(appointments, start_min: int, end_min: int) -> list[dict]:
    """Position appointments in a day column; overlapping ones share the width."""
    span = end_min - start_min
    events = []
    for appt in appointments:
        s = max(to_minutes(appt.start_time), start_min)
        e = min(to_minutes(appt.end_time), end_min)
        if e > s:
            events.append({"appt": appt, "start": s, "end": e})
    events.sort(key=lambda ev: (ev["start"], -ev["end"]))

    clusters, current, cluster_end = [], [], -1
    for ev in events:
        if current and ev["start"] >= cluster_end:
            clusters.append(current)
            current = []
        current.append(ev)
        cluster_end = max(cluster_end, ev["end"])
    if current:
        clusters.append(current)

    for cluster in clusters:
        lane_ends: list[int] = []
        for ev in cluster:
            for lane, lane_end in enumerate(lane_ends):
                if ev["start"] >= lane_end:
                    lane_ends[lane] = ev["end"]
                    ev["lane"] = lane
                    break
            else:
                ev["lane"] = len(lane_ends)
                lane_ends.append(ev["end"])
        for ev in cluster:
            ev["lanes"] = len(lane_ends)

    for ev in events:
        ev["top"] = round((ev["start"] - start_min) / span * 100, 4)
        ev["height"] = round((ev["end"] - ev["start"]) / span * 100, 4)
        ev["left"] = round(ev["lane"] / ev["lanes"] * 100, 4)
        ev["width"] = round(100 / ev["lanes"], 4)
        ev["compact"] = ev["end"] - ev["start"] <= 30
    return events


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def now_marker(day: date, start_min: int, end_min: int) -> float | None:
    now = timezone.localtime()
    if now.date() != day:
        return None
    minutes = now.hour * 60 + now.minute
    if not start_min <= minutes <= end_min:
        return None
    return round((minutes - start_min) / (end_min - start_min) * 100, 4)


def combine(day: date, minutes: int) -> datetime:
    return timezone.make_aware(datetime.combine(day, from_minutes(minutes)))
