from collections import defaultdict
from datetime import datetime, timedelta
from unittest import mock

from django.conf import settings
from django.db.models import Q
from django.test import TestCase
from django.utils import timezone

from clinic import scheduling
from clinic.demo import seed_demo
from clinic.models import Appointment, Dentist, Patient, Service


class SeedTests(TestCase):
    """The demo data must look like a real, valid diary."""

    @classmethod
    def setUpTestData(cls):
        cls.stats = seed_demo()

    def test_counts(self):
        self.assertEqual(self.stats["services"], Service.objects.count())
        self.assertEqual(self.stats["dentists"], Dentist.objects.count())
        self.assertEqual(self.stats["patients"], Patient.objects.count())
        self.assertEqual(self.stats["appointments"], Appointment.objects.count())
        self.assertGreater(self.stats["patients"], 100)
        self.assertGreater(self.stats["appointments"], 300)

    def test_no_double_bookings(self):
        by_dentist_day = defaultdict(list)
        for a in Appointment.objects.blocking():
            by_dentist_day[(a.dentist_id, a.date)].append(a)
        for appts in by_dentist_day.values():
            appts.sort(key=lambda a: a.start_time)
            for earlier, later in zip(appts, appts[1:]):
                self.assertLessEqual(earlier.end_time, later.start_time, f"{earlier} overlaps {later}")

    def test_patients_are_never_in_two_chairs(self):
        by_patient_day = defaultdict(list)
        for a in Appointment.objects.blocking():
            by_patient_day[(a.patient_id, a.date)].append(a)
        for appts in by_patient_day.values():
            appts.sort(key=lambda a: a.start_time)
            for earlier, later in zip(appts, appts[1:]):
                self.assertLessEqual(earlier.end_time, later.start_time, f"{earlier} overlaps {later}")

    def test_appointments_fit_working_hours(self):
        dentists = {d.pk: d for d in Dentist.objects.prefetch_related("services")}
        offered = {pk: {s.pk for s in d.services.all()} for pk, d in dentists.items()}
        for a in Appointment.objects.all():
            windows = scheduling.working_windows(dentists[a.dentist_id], a.date)
            start, end = scheduling.to_minutes(a.start_time), scheduling.to_minutes(a.end_time)
            self.assertTrue(any(ws <= start and end <= we for ws, we in windows), f"{a} is outside working hours")
            self.assertIn(a.service_id, offered[a.dentist_id], f"{a}: dentist does not offer the service")

    def test_statuses_match_the_clock(self):
        now = timezone.now()
        for a in Appointment.objects.all():
            if a.end_at <= now:
                self.assertIn(a.status, {"completed", "no_show", "cancelled"}, a)
            elif a.start_at > now:
                self.assertIn(a.status, {"pending", "confirmed", "cancelled"}, a)

    def test_only_online_requests_wait_for_confirmation(self):
        pending = Appointment.objects.filter(status=Appointment.Status.PENDING)
        self.assertTrue(pending.exists())
        self.assertFalse(pending.exclude(channel=Appointment.Channel.ONLINE).exists())

    def test_reseeding_replaces_the_data(self):
        old_ids = set(Appointment.objects.values_list("pk", flat=True))
        again = seed_demo()
        for key in ("services", "dentists", "patients"):
            self.assertEqual(again[key], self.stats[key])
        self.assertEqual(Patient.objects.count(), again["patients"])
        self.assertEqual(Appointment.objects.count(), again["appointments"])
        self.assertFalse(Appointment.objects.filter(pk__in=old_ids).exists())


class SeedAcrossDaysTests(TestCase):
    """Without a shared database, each server instance seeds its own copy of the demo data.

    Copies started on different days must still offer the same free times, or a time can show
    as free on one request and taken on the next.
    """

    def test_free_times_do_not_depend_on_the_day_the_data_was_seeded(self):
        earlier = timezone.make_aware(datetime(2026, 12, 17, 10, 0))
        later = earlier + timedelta(days=1, hours=4)
        horizon = later.date() + timedelta(days=settings.ONLINE_BOOKING_HORIZON_DAYS)
        bookable = Q(date=later.date(), start_time__gte=later.time()) | Q(date__gt=later.date(), date__lte=horizon)
        diaries = []
        for now in (earlier, later):
            with mock.patch("django.utils.timezone.now", return_value=now):
                seed_demo()
            taken = Appointment.objects.blocking().filter(bookable)
            diaries.append(set(taken.values_list(
                "dentist__last_name", "date", "start_time", "end_time", "status", "reference",
                "patient__first_name", "patient__last_name",
            )))
        self.assertGreater(len(diaries[0]), 300)
        self.assertEqual(diaries[0], diaries[1])

    def test_the_diary_reaches_past_the_online_booking_horizon(self):
        seed_demo()
        last = timezone.localdate() + timedelta(days=settings.ONLINE_BOOKING_HORIZON_DAYS)
        self.assertTrue(Appointment.objects.filter(date__gte=last).exists())
