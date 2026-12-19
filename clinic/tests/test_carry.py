"""A cancelled booking must give its time back, whichever server copy the visitor reaches.

A patient reported booking a date, cancelling the day before, and still seeing the time as
taken. The live demo runs without a shared database: each Vercel instance builds its own
SQLite copy of the demo data, so a booking or a cancellation made on one copy was unknown to
the others, and a new copy starts from the demo data alone.
"""

from datetime import datetime, time, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from clinic import carry, scheduling
from clinic.demo import seed_demo
from clinic.models import Appointment, Dentist, Service

from .base import ClinicTestCase, upcoming

MON = 0


def at_local(day, hour, minute=0):
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


def booking_data(**overrides):
    data = {
        "dentist": "any",
        "time": "09:00",
        "first_name": "Noah",
        "last_name": "Fischer",
        "email": "noah@example.com",
        "phone": "+1 415 555 0199",
        "notes": "",
        "consent": "on",
        "website": "",
    }
    data.update(overrides)
    return data


class CancelGivesTheTimeBackTests(ClinicTestCase):
    """One database: the reported steps, from booking to the next patient taking the time."""

    def free_times(self, client, day):
        url = reverse("clinic:booking_slots")
        params = {"service": self.checkup.pk, "dentist": self.okafor.pk, "date": day.isoformat()}
        return [slot["time"] for slot in client.get(url, params).json()["slots"]]

    def test_cancelling_the_day_before_frees_the_time_for_the_next_patient(self):
        day = upcoming(MON)
        data = booking_data(service=self.checkup.pk, dentist=str(self.okafor.pk), date=day.isoformat())
        self.client.post(reverse("clinic:book"), data)
        appt = Appointment.objects.get(channel=Appointment.Channel.ONLINE)
        self.assertNotIn("09:00", self.free_times(self.client, day))

        with mock.patch("django.utils.timezone.now", return_value=at_local(day - timedelta(days=1), 10)):
            detail = reverse("clinic:manage_booking_detail", args=[appt.reference])
            response = self.client.post(detail, {"action": "cancel"}, follow=True)
            self.assertContains(response, "Your appointment has been cancelled.")
            self.assertIn("09:00", self.free_times(self.client_class(), day))

            other = self.client_class()
            response = other.post(
                reverse("clinic:book"),
                {**data, "first_name": "Lena", "last_name": "Ortiz", "email": "lena@example.com"},
            )
            self.assertEqual(response.status_code, 302)

        taken = Appointment.objects.blocking().get(date=day, start_time=time(9, 0))
        self.assertEqual(taken.patient.first_name, "Lena")


@override_settings(EPHEMERAL_DEMO_DB=True)
class NewServerInstanceTests(TestCase):
    """Reseeding stands in for a request that reaches a fresh server instance."""

    def setUp(self):
        seed_demo()
        self.day = upcoming(MON)
        service, dentist = self.service(), self.dentist()
        self.time = scheduling.available_slots(service, self.day, dentist)[0]["time"]
        self.data = booking_data(service=service.pk, dentist=str(dentist.pk), date=self.day.isoformat(), time=self.time)

    # Primary keys change when the data is rebuilt, so look rows up by name each time.
    def service(self):
        return Service.objects.get(slug="check-up-clean")

    def dentist(self):
        return Dentist.objects.get(last_name="Okafor")

    def new_instance(self):
        seed_demo()

    def free_times(self, client=None):
        url = reverse("clinic:booking_slots")
        params = {"service": self.service().pk, "dentist": self.dentist().pk, "date": self.day.isoformat()}
        return [slot["time"] for slot in (client or self.client).get(url, params).json()["slots"]]

    def carried(self):
        cookie = self.client.cookies.get(carry.COOKIE_NAME)
        return carry.decode(cookie.value if cookie else "")

    def set_carried(self, records):
        self.client.cookies[carry.COOKIE_NAME] = carry.encode(records)

    def book(self):
        response = self.client.post(reverse("clinic:book"), self.data)
        self.assertEqual(response.status_code, 302)
        return Appointment.objects.get(patient__email="noah@example.com").reference

    def sign_in(self):
        self.client.force_login(get_user_model().objects.get(username="demo"))

    def test_booking_follows_the_patient_to_a_new_instance(self):
        reference = self.book()
        self.new_instance()
        detail = reverse("clinic:manage_booking_detail", args=[reference])
        response = self.client.get(detail)
        self.assertContains(response, reference)
        self.assertContains(response, "Cancel appointment")
        self.assertNotIn(self.time, self.free_times())

    def test_lookup_by_reference_and_email_works_on_a_new_instance(self):
        reference = self.book()
        self.new_instance()
        response = self.client.post(
            reverse("clinic:manage_booking"), {"reference": reference, "email": "NOAH@example.com"}
        )
        self.assertRedirects(response, reverse("clinic:manage_booking_detail", args=[reference]))

    def test_cancelled_time_stays_free_on_every_instance(self):
        reference = self.book()
        detail = reverse("clinic:manage_booking_detail", args=[reference])
        self.new_instance()
        self.client.post(detail, {"action": "cancel"})
        self.assertIn(self.time, self.free_times())
        self.new_instance()
        self.assertIn(self.time, self.free_times())
        self.assertContains(self.client.get(detail), "This appointment was cancelled.")
        appt = Appointment.objects.get(reference=reference)
        self.assertEqual(appt.status, Appointment.Status.CANCELLED)

    def test_another_patient_can_take_the_freed_time_on_a_new_instance(self):
        reference = self.book()
        self.client.post(reverse("clinic:manage_booking_detail", args=[reference]), {"action": "cancel"})
        self.new_instance()
        other = self.client_class()
        data = {**self.data, "service": self.service().pk, "dentist": str(self.dentist().pk)}
        response = other.post(reverse("clinic:book"), {**data, "first_name": "Lena", "email": "lena@example.com"})
        self.assertEqual(response.status_code, 302)

    def test_a_cancellation_reaches_an_instance_that_still_has_the_booking(self):
        reference = self.book()
        stale = Appointment.objects.get(reference=reference)
        detail = reverse("clinic:manage_booking_detail", args=[reference])
        self.client.post(detail, {"action": "cancel"})
        # This instance missed the cancellation: it still holds the booking as pending.
        Appointment.objects.filter(pk=stale.pk).update(
            status=Appointment.Status.PENDING, status_changed_at=stale.status_changed_at
        )
        self.assertIn(self.time, self.free_times())
        self.assertEqual(Appointment.objects.get(pk=stale.pk).status, Appointment.Status.CANCELLED)

    def test_a_later_change_by_someone_else_is_kept(self):
        reference = self.book()
        # The front desk confirms the request on this instance from another browser.
        Appointment.objects.filter(reference=reference).update(
            status=Appointment.Status.CONFIRMED, status_changed_at=timezone.now() + timedelta(seconds=5)
        )
        self.client.get(reverse("clinic:home"))
        self.assertEqual(Appointment.objects.get(reference=reference).status, Appointment.Status.CONFIRMED)

    def test_receptionist_changes_in_the_same_browser_are_carried(self):
        reference = self.book()
        self.sign_in()
        appt = Appointment.objects.get(reference=reference)
        self.client.post(reverse("clinic:appointment_status", args=[appt.pk]), {"status": "confirmed"})
        self.new_instance()
        self.assertFalse(Appointment.objects.filter(reference=reference).exists())
        self.client.get(reverse("clinic:dashboard"))
        self.assertEqual(Appointment.objects.get(reference=reference).status, "confirmed")

    def test_changes_to_demo_appointments_are_carried(self):
        demo = Appointment.objects.filter(status="pending", date__gt=timezone.localdate()).first()
        self.sign_in()
        self.client.post(reverse("clinic:appointment_status", args=[demo.pk]), {"status": "confirmed"})
        self.new_instance()
        self.assertEqual(Appointment.objects.get(reference=demo.reference).status, "pending")
        self.client.get(reverse("clinic:dashboard"))
        self.assertEqual(Appointment.objects.get(reference=demo.reference).status, "confirmed")

    def test_deleted_appointments_stay_deleted(self):
        demo = Appointment.objects.filter(date__gt=timezone.localdate()).first()
        self.sign_in()
        self.client.post(reverse("clinic:appointment_delete", args=[demo.pk]))
        self.new_instance()
        self.client.get(reverse("clinic:dashboard"))
        self.assertFalse(Appointment.objects.filter(reference=demo.reference).exists())

    def test_deleted_patients_bookings_do_not_come_back(self):
        reference = self.book()
        self.sign_in()
        appt = Appointment.objects.get(reference=reference)
        self.client.post(reverse("clinic:patient_delete", args=[appt.patient_id]))
        self.client.get(reverse("clinic:dashboard"))
        self.assertFalse(Appointment.objects.filter(reference=reference).exists())

    def test_demo_reset_forgets_carried_bookings(self):
        reference = self.book()
        self.sign_in()
        self.client.post(reverse("clinic:demo_reset"))
        self.assertEqual(self.carried(), [])
        self.client.get(reverse("clinic:dashboard"))
        self.assertFalse(Appointment.objects.filter(reference=reference).exists())

    def test_signing_out_keeps_carried_bookings(self):
        reference = self.book()
        self.sign_in()
        self.client.post(reverse("clinic:logout"))
        self.new_instance()
        self.client.get(reverse("clinic:home"))
        self.assertTrue(Appointment.objects.filter(reference=reference).exists())

    def test_only_the_newest_changes_are_carried(self):
        at = timezone.now().isoformat()
        self.set_carried([{"ref": f"IO-OLD{n:03d}", "at": at, "gone": 1} for n in range(carry.LIMIT)])
        reference = self.book()
        records = self.carried()
        self.assertEqual(len(records), carry.LIMIT)
        self.assertEqual(records[0]["ref"], reference)

    def test_the_cookie_stays_under_the_browser_limit(self):
        noise = "".join(chr(0x4E00 + (n * 7919) % 20000) for n in range(400))  # text that barely compresses
        big = {
            "ref": "IO-ABCDEF", "at": timezone.now().isoformat(), "made": timezone.now().isoformat(),
            "status": "pending", "channel": "online", "service": "check-up-clean", "dentist": ["Amara", "Okafor"],
            "date": "2026-12-21", "start": "09:00", "end": "09:45", "patient": [noise[:40], noise[40:80], "a@example.com", "1"],
            "notes": noise[:carry.NOTES_LIMIT], "internal": noise[200:200 + carry.INTERNAL_LIMIT],
        }
        records = carry.fit([dict(big, ref=f"IO-BIG{n:03d}") for n in range(carry.LIMIT)])
        self.assertTrue(records)
        self.assertLessEqual(len(carry.encode(records)), carry.COOKIE_BUDGET)

    def test_damaged_or_forged_cookies_are_ignored(self):
        self.set_carried([{"ref": "IO-BROKEN"}, "nonsense", {"ref": "IO-NODATE", "service": "x"}])
        self.assertEqual(self.client.get(reverse("clinic:home")).status_code, 200)
        at = timezone.now().isoformat()
        self.set_carried([{"ref": "IO-HALF", "at": at, "status": "pending", "dentist": "nobody", "patient": 7}])
        self.assertEqual(self.client.get(reverse("clinic:book")).status_code, 200)
        self.assertFalse(Appointment.objects.filter(reference="IO-HALF").exists())
        self.client.cookies[carry.COOKIE_NAME] = "forged-value"
        self.assertEqual(self.client.get(reverse("clinic:home")).status_code, 200)

    def test_a_failed_restore_does_not_break_the_page(self):
        self.book()
        self.new_instance()
        with mock.patch("clinic.carry._write", side_effect=RuntimeError("disk full")), self.assertLogs("clinic.carry"):
            self.assertEqual(self.client.get(reverse("clinic:home")).status_code, 200)

    @override_settings(EPHEMERAL_DEMO_DB=False)
    def test_a_shared_database_needs_no_carrying(self):
        reference = self.book()
        self.assertEqual(self.carried(), [])
        self.new_instance()
        self.client.get(reverse("clinic:manage_booking"))
        self.assertFalse(Appointment.objects.filter(reference=reference).exists())
