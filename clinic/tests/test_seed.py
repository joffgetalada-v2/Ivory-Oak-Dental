from collections import defaultdict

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
