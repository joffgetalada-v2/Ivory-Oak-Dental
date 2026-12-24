from collections import defaultdict
from datetime import date, datetime, time, timedelta
from unittest import mock

from django.conf import settings
from django.db.models import Q
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from clinic import scheduling
from clinic.demo import refresh_demo, seed_demo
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


def clock(*when):
    return mock.patch("django.utils.timezone.now", return_value=timezone.make_aware(datetime(*when)))


class NightlyRefreshTests(TestCase):
    """The nightly job keeps a shared demo current and never undoes what visitors did."""

    loaded_to = date(2027, 2, 9)

    @classmethod
    def setUpTestData(cls):
        with clock(2026, 12, 19, 20, 52):
            seed_demo()

    def assertNoOverlaps(self):
        for key in ("dentist_id", "patient_id"):
            by_day = defaultdict(list)
            for a in Appointment.objects.blocking().order_by("start_time"):
                by_day[(getattr(a, key), a.date)].append(a)
            for visits in by_day.values():
                for earlier, later in zip(visits, visits[1:]):
                    self.assertLessEqual(earlier.end_time, later.start_time, f"{earlier} overlaps {later}")

    def test_the_diary_stays_current(self):
        unfinished = [Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN]
        for night in ((2026, 12, 20), (2026, 12, 21), (2027, 1, 4)):  # nothing ran for two weeks
            with clock(*night, 3, 5):
                refresh_demo()
            today = date(*night)
            horizon = [today + timedelta(days=n) for n in range(settings.ONLINE_BOOKING_HORIZON_DAYS + 8)]
            booked = set(Appointment.objects.filter(date__gte=today).values_list("date", flat=True))
            self.assertEqual([day for day in horizon if scheduling.is_open(day) and day not in booked], [])
            self.assertFalse(Appointment.objects.filter(date__lt=today, status__in=unfinished).exists())
        self.assertNoOverlaps()
        past = Appointment.objects.filter(date__gte=date(2026, 12, 20), date__lt=date(2027, 1, 4))
        self.assertGreater(past.filter(status=Appointment.Status.NO_SHOW).count(), 0)
        self.assertGreater(past.filter(status=Appointment.Status.COMPLETED).count(), 100)

    def test_it_keeps_what_visitors_did(self):
        with clock(2026, 12, 19, 21, 30):
            cancelled, deleted, dentist_visit = Appointment.objects.filter(
                date=date(2026, 12, 29), status=Appointment.Status.CONFIRMED
            )[:3]
            cancelled.set_status(Appointment.Status.CANCELLED)
            cancelled.save()
            deleted.delete()
            newcomer = Patient.objects.create(first_name="Mia", last_name="Added-Today", phone="(415) 555-0199")
            Appointment.objects.create(
                patient=newcomer, dentist=dentist_visit.dentist, service=dentist_visit.service,
                date=date(2026, 12, 30), start_time=time(17, 45), end_time=time(18), status=Appointment.Status.PENDING,
                status_changed_at=timezone.now(),
            )
            # As many as the demo has patients, so any mix-up would give some of them a visit.
            Patient.objects.bulk_create(
                Patient(first_name="Leo", last_name=f"Added-{n}", phone="(415) 555-0198") for n in range(400)
            )
        upcoming = Appointment.objects.filter(date__gte=date(2026, 12, 20), date__lte=self.loaded_to).order_by("pk")
        visits, patients = list(upcoming.values()), list(Patient.objects.order_by("pk").values())
        with clock(2026, 12, 20, 3, 5):
            self.assertGreater(refresh_demo()["added"], 0)
        self.assertEqual(list(upcoming.values()), visits)
        self.assertEqual(list(Patient.objects.order_by("pk").values()), patients)
        self.assertEqual(newcomer.appointments.count(), 1)
        added = Patient.objects.filter(first_name="Leo", last_name__startswith="Added-")
        self.assertFalse(Appointment.objects.filter(patient__in=added).exists())

    def test_a_visitors_own_visit_is_never_a_no_show(self):
        with clock(2026, 12, 19, 21, 30):
            Appointment.objects.filter(date=date(2026, 12, 21)).update(status_changed_at=timezone.now())
        with clock(2026, 12, 22, 3, 5):
            refresh_demo()
        self.assertFalse(Appointment.objects.filter(date=date(2026, 12, 21), status="no_show").exists())

    def test_a_second_run_changes_nothing(self):
        with clock(2026, 12, 21, 3, 5):
            refresh_demo()
            visits, patients = list(Appointment.objects.values()), list(Patient.objects.values())
            self.assertEqual(refresh_demo(), {"completed": 0, "no_shows": 0, "added": 0})
        self.assertEqual(list(Appointment.objects.values()), visits)
        self.assertEqual(list(Patient.objects.values()), patients)

    def test_new_days_leave_room_for_visits_staff_already_booked(self):
        day = self.loaded_to + timedelta(days=1)
        dentist = Dentist.objects.get(last_name="Okafor")
        with clock(2026, 12, 19, 21, 30):
            booked = Appointment.objects.create(
                patient=Patient.objects.first(), dentist=dentist, service=dentist.services.first(),
                date=day, start_time=time(9), end_time=time(12), status_changed_at=timezone.now(),
            )
        with clock(2026, 12, 20, 3, 5):
            refresh_demo()
        morning = Appointment.objects.filter(date=day, dentist=dentist, start_time__lt=time(12))
        self.assertEqual(list(morning), [booked])
        self.assertGreater(Appointment.objects.filter(date=day).count(), 5)
        self.assertNoOverlaps()

    def test_patients_keep_joining(self):
        month_start = timezone.make_aware(datetime(2027, 1, 1))
        for day in range(1, 32):
            with clock(2027, 1, day, 3, 5):
                refresh_demo()
        self.assertIn(Patient.objects.filter(created_at__gte=month_start).count(), range(6, 13))

    def test_a_clinic_without_loaded_visits_gets_none(self):
        Appointment.objects.all().delete()
        with clock(2026, 12, 20, 3, 5):
            self.assertEqual(refresh_demo(), {"completed": 0, "no_shows": 0, "added": 0})

    @override_settings(CRON_SECRET="")
    def test_a_booking_cancelled_the_day_before_frees_its_time(self):
        """Book, let several nights pass, then cancel in another browser the day before the visit."""
        dentist = Dentist.objects.get(last_name="Okafor")
        query = {"service": dentist.services.first().pk, "date": "2026-12-29", "dentist": dentist.pk}
        slots, nightly = reverse("clinic:booking_slots"), reverse("clinic:cron_refresh_demo")

        def free_times():
            return [slot["time"] for slot in Client().get(slots, query).json()["slots"]]

        with clock(2026, 12, 21, 10, 0):
            at = free_times()[0]
            Client().post(reverse("clinic:book"), {
                **query, "time": at, "first_name": "Nora", "last_name": "Client", "email": "nora@example.com",
                "phone": "(415) 555-0177", "consent": "on", "website": "",
            })
            self.assertNotIn(at, free_times())
        booking = Appointment.objects.get(patient__email="nora@example.com")

        for day in range(22, 29):
            with clock(2026, 12, day, 3, 5):
                self.assertEqual(self.client.get(nightly, HTTP_USER_AGENT="vercel-cron/1.0").status_code, 200)

        with clock(2026, 12, 28, 15, 0):
            self.assertNotIn(at, free_times())
            browser = Client()
            found = browser.post(
                reverse("clinic:manage_booking"), {"reference": booking.reference, "email": "nora@example.com"}
            )
            detail = reverse("clinic:manage_booking_detail", args=[booking.reference])
            self.assertRedirects(found, detail)
            browser.post(detail, {"action": "cancel"})
            self.assertIn(at, free_times())
        with clock(2026, 12, 29, 3, 5):
            self.client.get(nightly, HTTP_USER_AGENT="vercel-cron/1.0")
            self.assertIn(at, free_times())
        booking.refresh_from_db()
        self.assertEqual(booking.status, Appointment.Status.CANCELLED)
