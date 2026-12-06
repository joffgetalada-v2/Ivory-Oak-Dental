from datetime import date, time, timedelta
from decimal import Decimal

from django.utils import timezone

from clinic.models import Appointment, Dentist

from .base import ClinicTestCase, upcoming


class ModelTests(ClinicTestCase):
    def test_appointment_defaults_from_service(self):
        appt = self.book(day=upcoming(0), start=time(9, 0))
        self.assertRegex(appt.reference, r"^IO-[A-Z0-9]{6}$")
        self.assertEqual(appt.end_time, time(9, 45))
        self.assertEqual(appt.price, Decimal("120"))
        self.assertEqual(appt.duration_minutes, 45)

    def test_references_are_unique(self):
        day = upcoming(0)
        refs = {self.book(day=day, start=time(9 + i, 0)).reference for i in range(5)}
        self.assertEqual(len(refs), 5)

    def test_status_tone_and_blocking(self):
        appt = self.book(day=upcoming(0), start=time(9, 0), status=Appointment.Status.PENDING)
        self.assertEqual(appt.tone, "amber")
        self.assertTrue(appt.is_blocking)
        appt.set_status(Appointment.Status.CANCELLED)
        self.assertEqual(appt.tone, "red")
        self.assertFalse(appt.is_blocking)
        self.assertIsNotNone(appt.status_changed_at)

    def test_online_cancellation_cutoff(self):
        future = self.book(day=upcoming(0), start=time(9, 0))
        self.assertTrue(future.can_cancel_online)
        past = self.book(day=timezone.localdate() - timedelta(days=3), start=time(9, 0))
        self.assertFalse(past.can_cancel_online)

    def test_patient_helpers(self):
        self.assertEqual(self.patient.full_name, "Sarah Miles")
        self.assertEqual(self.patient.initials, "SM")
        self.assertEqual(self.patient.code, f"P-{self.patient.pk:05d}")
        self.patient.date_of_birth = date(2000, 1, 1)
        self.assertGreaterEqual(self.patient.age, 25)

    def test_dentist_helpers(self):
        self.assertEqual(self.okafor.full_name, "Dr. Amara Okafor")
        self.assertEqual(self.okafor.working_days_display, "Mon – Fri")
        self.assertTrue(self.okafor.works_on(upcoming(0)))
        self.assertFalse(self.okafor.works_on(upcoming(5)))
        tan = Dentist(first_name="Mei", last_name="Tan", title="Pediatric", working_days="0,2,4,5")
        self.assertEqual(tan.working_days_display, "Mon, Wed, Fri, Sat")

    def test_service_slug_and_price_label(self):
        from clinic.templatetags.clinic_tags import price_label

        self.assertEqual(self.checkup.slug, "check-up-clean")
        self.assertEqual(price_label(self.checkup), "$120")
        self.assertEqual(price_label(self.root_canal), "from $890")
