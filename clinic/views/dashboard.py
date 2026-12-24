"""Staff dashboard: overview, patients, appointments, calendar and clinic setup."""

import csv
import secrets
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, Max, Min, Q, Sum, Value
from django.db.models.functions import Concat
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_time
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from .. import carry, scheduling
from ..demo import demo_loaded_on, ensure_demo_user, seed_demo
from ..forms import AppointmentForm, DentistForm, PatientForm, ServiceForm, StatusForm
from ..models import Appointment, Dentist, Patient, Service

S = Appointment.Status

# Tells server instances apart in /healthz/ (each Vercel instance has its own demo database
# unless DATABASE_URL is set).
INSTANCE_ID = secrets.token_hex(4)


def _wants_json(request) -> bool:
    return request.headers.get("X-Requested-With") == "fetch" or "application/json" in request.headers.get(
        "Accept", ""
    )


def _safe_next(request, fallback: str) -> str:
    target = request.POST.get("next") or request.GET.get("next")
    if target and url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
        return target
    return fallback


class PartialTemplateMixin:
    """Render only the results partial for live search requests (``?partial=1``)."""

    partial_template_name = None

    def get_template_names(self):
        if self.request.GET.get("partial") and self.partial_template_name:
            return [self.partial_template_name]
        return super().get_template_names()


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------


@login_required
def home(request):
    now = timezone.localtime()
    today = now.date()
    month_start = today.replace(day=1)
    week_start = scheduling.week_start(today)

    todays = list(
        Appointment.objects.filter(date=today)
        .exclude(status=S.CANCELLED)
        .select_related("patient", "dentist", "service")
        .order_by("start_time")
    )
    remaining = [a for a in todays if a.status in (S.PENDING, S.CONFIRMED, S.CHECKED_IN)]
    next_up = next((a for a in remaining if a.end_at >= timezone.now()), None)

    pending = (
        Appointment.objects.filter(status=S.PENDING, date__gte=today)
        .select_related("patient", "dentist", "service")
        .order_by("date", "start_time")
    )
    completed_month = Appointment.objects.filter(status=S.COMPLETED, date__gte=month_start, date__lte=today)
    revenue = completed_month.aggregate(total=Sum("price"))["total"] or 0

    last_30 = Appointment.objects.filter(date__gte=today - timedelta(days=30), date__lt=today)
    finished = last_30.filter(status__in=[S.COMPLETED, S.NO_SHOW]).count()
    no_shows = last_30.filter(status=S.NO_SHOW).count()

    # Booked appointments per day for the coming week (chart).
    load = []
    for offset in range(7):
        day = today + timedelta(days=offset)
        load.append(
            {
                "date": day,
                "open": scheduling.is_open(day),
                "count": Appointment.objects.blocking().filter(date=day).count(),
            }
        )
    peak = max((d["count"] for d in load), default=0) or 1

    upcoming = (
        Appointment.objects.filter(date__gt=today, status__in=[S.CONFIRMED, S.PENDING])
        .select_related("patient", "dentist", "service")
        .order_by("date", "start_time")[:6]
    )
    month_start_dt = timezone.make_aware(datetime.combine(month_start, datetime.min.time()))
    context = {
        "today": today,
        "todays": todays,
        "remaining_count": len(remaining),
        "next_up": next_up,
        "pending": pending[:5],
        "pending_total": pending.count(),
        "week_count": Appointment.objects.blocking().filter(
            date__range=(week_start, week_start + timedelta(days=6))
        ).count(),
        "active_patients": Patient.objects.filter(is_archived=False).count(),
        "new_patients": Patient.objects.filter(created_at__gte=month_start_dt).count(),
        "revenue": revenue,
        "completed_count": completed_month.count(),
        "no_show_rate": round(no_shows / finished * 100) if finished else 0,
        "load": load,
        "peak": peak,
        "upcoming": upcoming,
        "recent_patients": Patient.objects.filter(is_archived=False).order_by("-created_at")[:5],
        "greeting": "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 18 else "Good evening",
    }
    return render(request, "dashboard/home.html", context)


# ---------------------------------------------------------------------------
# Patients
# ---------------------------------------------------------------------------

PATIENT_SORTS = {
    "name": ("last_name", "first_name"),
    "-name": ("-last_name", "-first_name"),
    "newest": ("-created_at",),
    "oldest": ("created_at",),
    "last_visit": ("-last_visit", "last_name"),
}


def patient_queryset(params):
    today = timezone.localdate()
    qs = Patient.objects.select_related("preferred_dentist").annotate(
        visit_count=Count("appointments", filter=Q(appointments__status=S.COMPLETED)),
        last_visit=Max("appointments__date", filter=Q(appointments__status=S.COMPLETED)),
        next_visit=Min(
            "appointments__date",
            filter=Q(appointments__date__gte=today, appointments__status__in=[S.PENDING, S.CONFIRMED]),
        ),
    )
    status = params.get("status", "active")
    if status == "active":
        qs = qs.filter(is_archived=False)
    elif status == "archived":
        qs = qs.filter(is_archived=True)

    query = (params.get("q") or "").strip()
    if query:
        qs = qs.annotate(full_name_search=Concat("first_name", Value(" "), "last_name"))
        condition = (
            Q(full_name_search__icontains=query)
            | Q(email__icontains=query)
            | Q(phone__icontains=query)
            | Q(insurance_member_id__icontains=query)
        )
        code = query.upper().removeprefix("P-")
        if code.isdigit():
            condition |= Q(pk=int(code))
        qs = qs.filter(condition)
    return qs.order_by(*PATIENT_SORTS.get(params.get("sort", "name"), PATIENT_SORTS["name"]))


class PatientListView(LoginRequiredMixin, PartialTemplateMixin, ListView):
    template_name = "dashboard/patients/list.html"
    partial_template_name = "dashboard/patients/_results.html"
    context_object_name = "patients"
    paginate_by = 12

    def get_queryset(self):
        return patient_queryset(self.request.GET)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            status=self.request.GET.get("status", "active"),
            sort=self.request.GET.get("sort", "name"),
            query=self.request.GET.get("q", ""),
            counts={
                "active": Patient.objects.filter(is_archived=False).count(),
                "archived": Patient.objects.filter(is_archived=True).count(),
            },
        )
        context["counts"]["all"] = context["counts"]["active"] + context["counts"]["archived"]
        return context


class PatientDetailView(LoginRequiredMixin, DetailView):
    model = Patient
    template_name = "dashboard/patients/detail.html"
    context_object_name = "patient"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        appointments = self.object.appointments.select_related("dentist", "service")
        completed = appointments.filter(status=S.COMPLETED)
        context.update(
            upcoming=appointments.upcoming().exclude(status__in=[S.CANCELLED, S.NO_SHOW]).order_by(
                "date", "start_time"
            ),
            history=appointments.past().order_by("-date", "-start_time")[:25],
            visit_count=completed.count(),
            total_spent=completed.aggregate(total=Sum("price"))["total"] or 0,
            no_show_count=appointments.filter(status=S.NO_SHOW).count(),
            last_visit=completed.order_by("-date").values_list("date", flat=True).first(),
        )
        return context


class PatientFormMixin(LoginRequiredMixin):
    model = Patient
    form_class = PatientForm
    template_name = "dashboard/patients/form.html"


class PatientCreateView(PatientFormMixin, CreateView):
    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"{self.object.full_name} was added to your patients.")
        if self.request.POST.get("then") == "book":
            return redirect(f"{reverse('clinic:appointment_create')}?patient={self.object.pk}")
        return response


class PatientUpdateView(PatientFormMixin, UpdateView):
    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Patient details saved.")
        return response


@login_required
@require_POST
def patient_archive(request, pk):
    patient = get_object_or_404(Patient, pk=pk)
    if patient.is_archived:
        patient.is_archived, patient.archived_at = False, None
        messages.success(request, f"{patient.full_name} was restored to active patients.")
    else:
        patient.is_archived, patient.archived_at = True, timezone.now()
        cancelled = patient.appointments.upcoming().filter(status__in=[S.PENDING, S.CONFIRMED])
        ids = list(cancelled.values_list("pk", flat=True))
        count = cancelled.update(status=S.CANCELLED, status_changed_at=timezone.now())
        for appointment in Appointment.objects.filter(pk__in=ids).select_related("patient", "dentist", "service"):
            carry.remember(request, appointment)
        extra = f" {count} upcoming appointment{'s' if count != 1 else ''} cancelled." if count else ""
        messages.success(request, f"{patient.full_name} was removed from active patients.{extra}")
    patient.save(update_fields=["is_archived", "archived_at", "updated_at"])
    return redirect(_safe_next(request, patient.get_absolute_url()))


class PatientDeleteView(LoginRequiredMixin, DeleteView):
    model = Patient
    template_name = "dashboard/patients/confirm_delete.html"
    context_object_name = "patient"
    success_url = reverse_lazy("clinic:patient_list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["appointment_count"] = self.object.appointments.count()
        return context

    def form_valid(self, form):
        name = self.object.full_name
        carried = carry.references(self.request) & set(self.object.appointments.values_list("reference", flat=True))
        response = super().form_valid(form)
        carry.forget(self.request, carried)
        messages.success(self.request, f"{name} and their appointment history were permanently deleted.")
        return response


@login_required
def patient_export(request):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="patients-{timezone.localdate():%Y-%m-%d}.csv"'
    writer = csv.writer(response)
    writer.writerow(
        ["Patient ID", "First name", "Last name", "E-mail", "Phone", "Date of birth", "Preferred dentist",
         "Insurance", "Completed visits", "Last visit", "Next appointment", "Status", "Added"]
    )
    for p in patient_queryset(request.GET):
        writer.writerow(
            [
                p.code, p.first_name, p.last_name, p.email, p.phone,
                p.date_of_birth.isoformat() if p.date_of_birth else "",
                p.preferred_dentist.full_name if p.preferred_dentist else "",
                p.insurance_provider, p.visit_count,
                p.last_visit.isoformat() if p.last_visit else "",
                p.next_visit.isoformat() if p.next_visit else "",
                "Archived" if p.is_archived else "Active",
                timezone.localtime(p.created_at).date().isoformat(),
            ]
        )
    return response


# ---------------------------------------------------------------------------
# Appointments
# ---------------------------------------------------------------------------

APPOINTMENT_TABS = [("upcoming", "Upcoming"), ("today", "Today"), ("past", "Past"), ("all", "All")]


class AppointmentListView(LoginRequiredMixin, PartialTemplateMixin, ListView):
    template_name = "dashboard/appointments/list.html"
    partial_template_name = "dashboard/appointments/_results.html"
    context_object_name = "appointments"
    paginate_by = 15

    def get_queryset(self):
        params = self.request.GET
        qs = Appointment.objects.select_related("patient", "dentist", "service")
        tab = params.get("tab", "upcoming")
        if tab == "today":
            qs = qs.filter(date=timezone.localdate()).order_by("start_time")
        elif tab == "past":
            qs = qs.past().order_by("-date", "-start_time")
        elif tab == "all":
            qs = qs.order_by("-date", "-start_time")
        else:
            qs = qs.upcoming().order_by("date", "start_time")
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        if params.get("dentist", "").isdigit():
            qs = qs.filter(dentist_id=int(params["dentist"]))
        day = parse_date(params.get("date", "") or "")
        if day:
            qs = qs.filter(date=day)
        query = (params.get("q") or "").strip()
        if query:
            qs = qs.annotate(patient_name=Concat("patient__first_name", Value(" "), "patient__last_name")).filter(
                Q(patient_name__icontains=query) | Q(reference__icontains=query) | Q(service__name__icontains=query)
            )
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        params = self.request.GET
        context.update(
            tabs=APPOINTMENT_TABS,
            tab=params.get("tab", "upcoming"),
            statuses=Appointment.Status.choices,
            dentists=Dentist.objects.all(),
            filters={k: params.get(k, "") for k in ("status", "dentist", "q", "date")},
        )
        return context


class AppointmentDetailView(LoginRequiredMixin, DetailView):
    model = Appointment
    template_name = "dashboard/appointments/detail.html"
    context_object_name = "appointment"

    def get_queryset(self):
        return Appointment.objects.select_related("patient", "dentist", "service", "created_by")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["statuses"] = Appointment.Status.choices
        context["patient_upcoming"] = (
            self.object.patient.appointments.upcoming()
            .exclude(pk=self.object.pk)
            .exclude(status__in=[S.CANCELLED, S.NO_SHOW])
            .select_related("service")[:3]
        )
        return context


class AppointmentFormMixin(LoginRequiredMixin):
    model = Appointment
    form_class = AppointmentForm
    template_name = "dashboard/appointments/form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["service_durations"] = {s.pk: s.duration_minutes for s in Service.objects.all()}
        context["dentist_services"] = {
            d.pk: list(d.services.values_list("pk", flat=True)) for d in Dentist.objects.prefetch_related("services")
        }
        return context


class AppointmentCreateView(AppointmentFormMixin, CreateView):
    def get_initial(self):
        initial = super().get_initial()
        params = self.request.GET
        for key in ("patient", "dentist", "service"):
            if params.get(key, "").isdigit():
                initial[key] = int(params[key])
        day = parse_date(params.get("date", "") or "")
        initial["date"] = day or timezone.localdate()
        at = parse_time(params.get("time", "") or "")
        if at:
            initial["start_time"] = at
        initial.setdefault("status", S.CONFIRMED)
        initial.setdefault("channel", Appointment.Channel.PHONE)
        return initial

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        form.instance.status_changed_at = timezone.now()
        response = super().form_valid(form)
        a = self.object
        carry.remember(self.request, a)
        messages.success(
            self.request,
            f"Booked {a.patient.full_name} with {a.dentist.full_name} on {a.date:%a %d %b} at "
            f"{scheduling.time_label(scheduling.to_minutes(a.start_time))}.",
        )
        return response


class AppointmentUpdateView(AppointmentFormMixin, UpdateView):
    def form_valid(self, form):
        if "status" in form.changed_data:
            form.instance.status_changed_at = timezone.now()
        response = super().form_valid(form)
        carry.remember(self.request, self.object)
        messages.success(self.request, f"Appointment {self.object.reference} updated.")
        return response


@login_required
@require_POST
def appointment_status(request, pk):
    appointment = get_object_or_404(Appointment.objects.select_related("patient", "dentist", "service"), pk=pk)
    form = StatusForm(request.POST)
    error = None
    if not form.is_valid():
        error = "Unknown status."
    else:
        new_status = form.cleaned_data["status"]
        if new_status in Appointment.BLOCKING_STATUSES and not appointment.is_blocking:
            clash = scheduling.find_conflicts(
                day=appointment.date,
                start=appointment.start_time,
                end=appointment.end_time,
                dentist=appointment.dentist,
                exclude_id=appointment.pk,
            ).first()
            if clash:
                error = f"{appointment.dentist.full_name} is already booked at that time ({clash.patient.full_name})."
        if not error:
            appointment.set_status(new_status)
            appointment.save(update_fields=["status", "status_changed_at", "updated_at"])
            carry.remember(request, appointment)

    message = error or f"{appointment.patient.full_name}: {appointment.get_status_display().lower()}."
    if _wants_json(request):
        return JsonResponse(
            {
                "ok": error is None,
                "message": message,
                "status": appointment.status,
                "label": appointment.get_status_display(),
                "tone": appointment.tone,
            },
            status=400 if error else 200,
        )
    (messages.error if error else messages.success)(request, message)
    return redirect(_safe_next(request, appointment.get_absolute_url()))


class AppointmentDeleteView(LoginRequiredMixin, DeleteView):
    model = Appointment
    template_name = "dashboard/appointments/confirm_delete.html"
    context_object_name = "appointment"
    success_url = reverse_lazy("clinic:appointment_list")

    def form_valid(self, form):
        reference = self.object.reference
        response = super().form_valid(form)
        carry.forget(self.request, [reference])
        messages.success(self.request, f"Appointment {reference} was deleted.")
        return response


@login_required
@require_GET
def staff_slots(request):
    """Free start times for the staff appointment form (no online lead time)."""
    try:
        service = Service.objects.get(pk=int(request.GET.get("service", "")))
        dentist = Dentist.objects.get(pk=int(request.GET.get("dentist", "")))
    except (ValueError, Service.DoesNotExist, Dentist.DoesNotExist):
        return JsonResponse({"slots": [], "message": "Choose a treatment and a dentist to see free times."})
    day = parse_date(request.GET.get("date", "") or "")
    if day is None:
        return JsonResponse({"slots": [], "message": "Choose a date to see free times."})
    exclude = request.GET.get("exclude")
    slots = scheduling.available_slots(service, day, dentist, exclude_id=int(exclude) if exclude and exclude.isdigit() else None)
    message = ""
    if not slots:
        if not scheduling.is_open(day):
            message = f"The clinic is closed on {day:%A}s."
        elif not dentist.works_on(day):
            message = f"{dentist.full_name} doesn't work on {day:%A}s ({dentist.working_days_display})."
        else:
            message = "No free time left for this treatment on that day."
    return JsonResponse({"slots": slots, "message": message})


# ---------------------------------------------------------------------------
# Calendar
# ---------------------------------------------------------------------------


def _unavailable_blocks(windows, start_min, end_min):
    span = end_min - start_min
    blocks = scheduling.subtract_intervals([(start_min, end_min)], windows)
    return [
        {"top": round((s - start_min) / span * 100, 4), "height": round((e - s) / span * 100, 4)}
        for s, e in blocks
    ]


@login_required
def calendar(request):
    view = request.GET.get("view", "day")
    day = parse_date(request.GET.get("date", "") or "") or timezone.localdate()
    dentists = list(Dentist.objects.filter(is_active=True))
    dentist_filter = request.GET.get("dentist", "")
    shown_statuses = [S.PENDING, S.CONFIRMED, S.CHECKED_IN, S.COMPLETED, S.NO_SHOW]

    if view == "day":
        days = [day]
        start_min, end_min = scheduling.calendar_bounds(days)
        appts = list(
            Appointment.objects.filter(date=day, status__in=shown_statuses).select_related("patient", "service", "dentist")
        )
        columns = []
        for dentist in dentists:
            windows = scheduling.working_windows(dentist, day)
            columns.append(
                {
                    "title": dentist.full_name,
                    "initials": dentist.initials,
                    "subtitle": dentist.title,
                    "color": dentist.color,
                    "date": day,
                    "dentist_id": dentist.pk,
                    "is_today": day == timezone.localdate(),
                    "off": not windows,
                    "blocks": _unavailable_blocks(windows, start_min, end_min),
                    "events": scheduling.layout_events(
                        [a for a in appts if a.dentist_id == dentist.pk], start_min, end_min
                    ),
                    "now": scheduling.now_marker(day, start_min, end_min),
                }
            )
        prev_day, next_day = day - timedelta(days=1), day + timedelta(days=1)
        label = f"{day:%A}, {day.day} {day:%B %Y}"
    else:
        view = "week"
        start = scheduling.week_start(day)
        days = [start + timedelta(days=i) for i in range(7)]
        if not scheduling.is_open(days[-1]):
            days = days[:-1]
        start_min, end_min = scheduling.calendar_bounds(days)
        appts = Appointment.objects.filter(date__range=(days[0], days[-1]), status__in=shown_statuses).select_related(
            "patient", "service", "dentist"
        )
        if dentist_filter.isdigit():
            appts = appts.filter(dentist_id=int(dentist_filter))
        appts = list(appts)
        columns = []
        for d in days:
            opening = scheduling.opening_window(d)
            windows = (
                scheduling.subtract_intervals([opening], scheduling.break_windows(d)) if opening else []
            )
            columns.append(
                {
                    "title": f"{d:%a}",
                    "subtitle": f"{d.day} {d:%b}",
                    "date": d,
                    "dentist_id": int(dentist_filter) if dentist_filter.isdigit() else None,
                    "is_today": d == timezone.localdate(),
                    "off": not opening,
                    "blocks": _unavailable_blocks(windows, start_min, end_min),
                    "events": scheduling.layout_events([a for a in appts if a.date == d], start_min, end_min),
                    "now": scheduling.now_marker(d, start_min, end_min),
                }
            )
        prev_day, next_day = day - timedelta(days=7), day + timedelta(days=7)
        end_label = days[-1]
        label = (
            f"{days[0].day} – {end_label.day} {end_label:%B %Y}"
            if days[0].month == end_label.month
            else f"{days[0].day} {days[0]:%b} – {end_label.day} {end_label:%b %Y}"
        )

    hours = [
        {"label": scheduling.time_label(m).replace(":00", ""), "top": round((m - start_min) / (end_min - start_min) * 100, 4)}
        for m in range(start_min, end_min, 60)
    ]
    return render(
        request,
        "dashboard/calendar.html",
        {
            "view": view,
            "day": day,
            "label": label,
            "columns": columns,
            "hours": hours,
            "start_min": start_min,
            "end_min": end_min,
            "grid_height": (end_min - start_min) * 1.6,
            "prev_day": prev_day,
            "next_day": next_day,
            "today": timezone.localdate(),
            "dentists": dentists,
            "dentist_filter": dentist_filter,
            "event_count": len(appts),
        },
    )


# ---------------------------------------------------------------------------
# Team & services
# ---------------------------------------------------------------------------


class DentistListView(LoginRequiredMixin, ListView):
    template_name = "dashboard/team/list.html"
    context_object_name = "dentists"

    def get_queryset(self):
        today = timezone.localdate()
        return Dentist.objects.prefetch_related("services").annotate(
            upcoming_count=Count(
                "appointments",
                filter=Q(appointments__date__gte=today, appointments__status__in=[S.PENDING, S.CONFIRMED]),
            ),
            today_count=Count(
                "appointments",
                filter=Q(appointments__date=today, appointments__status__in=Appointment.BLOCKING_STATUSES),
            ),
        )


class DentistFormMixin(LoginRequiredMixin):
    model = Dentist
    form_class = DentistForm
    template_name = "dashboard/team/form.html"
    success_url = reverse_lazy("clinic:dentist_list")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"{self.object.full_name} saved.")
        return response


class DentistCreateView(DentistFormMixin, CreateView):
    pass


class DentistUpdateView(DentistFormMixin, UpdateView):
    pass


class ServiceListView(LoginRequiredMixin, ListView):
    template_name = "dashboard/services/list.html"
    context_object_name = "services"

    def get_queryset(self):
        return Service.objects.prefetch_related("dentists").annotate(
            booked_count=Count("appointments", filter=Q(appointments__status__in=Appointment.BLOCKING_STATUSES))
        )


class ServiceFormMixin(LoginRequiredMixin):
    model = Service
    form_class = ServiceForm
    template_name = "dashboard/services/form.html"
    success_url = reverse_lazy("clinic:service_list")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"{self.object.name} saved.")
        return response


class ServiceCreateView(ServiceFormMixin, CreateView):
    pass


class ServiceUpdateView(ServiceFormMixin, UpdateView):
    pass


# ---------------------------------------------------------------------------
# Demo helpers
# ---------------------------------------------------------------------------


@require_POST
def demo_login(request):
    if not settings.DEMO_MODE:
        raise Http404
    user = ensure_demo_user()
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    messages.success(request, f"Welcome, {user.first_name}! You're signed in as the demo receptionist.")
    return redirect(_safe_next(request, reverse("clinic:dashboard")))


@login_required
@require_POST
def demo_reset(request):
    if not settings.DEMO_MODE:
        raise Http404
    stats = seed_demo()
    carry.clear(request)
    messages.success(
        request, f"Demo data reset: {stats['patients']} patients and {stats['appointments']} appointments."
    )
    return redirect("clinic:dashboard")


@require_GET
def cron_reset_demo(request):
    """Nightly reset for persistent demo databases, called by Vercel Cron (see vercel.json).

    With CRON_SECRET set, Vercel sends it and any other call is refused. Without it, the call must
    carry Vercel Cron's user agent and resets at most once per clinic day. A user agent can be
    faked, but that gains nothing: any visitor can already reset the demo from the dashboard.
    """
    if settings.CRON_SECRET:
        allowed = request.headers.get("Authorization") == f"Bearer {settings.CRON_SECRET}"
    else:
        allowed = request.headers.get("User-Agent", "").startswith("vercel-cron/")
    if not (settings.DEMO_MODE and allowed):
        return JsonResponse({"ok": False}, status=401)
    if not settings.CRON_SECRET and demo_loaded_on() == timezone.localdate():
        return JsonResponse({"ok": True, "skipped": "Today's demo data is already loaded."})
    return JsonResponse({"ok": True, **seed_demo()})


@require_GET
def healthz(request):
    from django.db import connection

    return JsonResponse(
        {
            "ok": True,
            "database": connection.vendor,
            # True when this instance holds its own copy of the demo data (no DATABASE_URL).
            "per_instance": settings.EPHEMERAL_DEMO_DB,
            "instance": INSTANCE_ID,
            "patients": Patient.objects.count(),
        }
    )
