from datetime import date, time, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from clinic.models import Appointment, Dentist, Patient, Service


def upcoming(weekday: int, min_days: int = 3) -> date:
    """The first ``weekday`` (0 = Monday) at least ``min_days`` from today.

    Tests book a few days ahead so the online lead time and "today" never matter.
    """
    day = timezone.localdate() + timedelta(days=min_days)
    while day.weekday() != weekday:
        day += timedelta(days=1)
    return day


class ClinicTestCase(TestCase):
    """Two services, two dentists, one patient and a staff user."""

    @classmethod
    def setUpTestData(cls):
        cls.checkup = Service.objects.create(
            name="Check-up & Clean", summary="Exam, scale and polish.", duration_minutes=45, price=120
        )
        cls.root_canal = Service.objects.create(
            name="Root Canal Treatment",
            category=Service.Category.RESTORATIVE,
            summary="Save the tooth.",
            duration_minutes=90,
            price=890,
            price_from=True,
        )
        cls.okafor = Dentist.objects.create(
            first_name="Amara",
            last_name="Okafor",
            title="General Dentist",
            working_days="0,1,2,3,4",
            start_time=time(9),
            end_time=time(17),
            color="#2F6F5E",
        )
        cls.okafor.services.set([cls.checkup, cls.root_canal])
        cls.bennett = Dentist.objects.create(
            first_name="Lucas",
            last_name="Bennett",
            title="Orthodontist",
            working_days="1,2,3,4,5",
            start_time=time(9),
            end_time=time(17),
            color="#B7834D",
        )
        cls.bennett.services.set([cls.checkup])
        cls.patient = Patient.objects.create(
            first_name="Sarah", last_name="Miles", phone="(415) 555-0100", email="sarah@example.com"
        )
        cls.staff = get_user_model().objects.create_user("frontdesk", password="pw-12345", first_name="Fran")

    def book(self, *, day, start, dentist=None, service=None, patient=None, status=None, **extra):
        return Appointment.objects.create(
            patient=patient or self.patient,
            dentist=dentist or self.okafor,
            service=service or self.checkup,
            date=day,
            start_time=start,
            status=status or Appointment.Status.CONFIRMED,
            **extra,
        )

    def login(self):
        self.client.force_login(self.staff)
