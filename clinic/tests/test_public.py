from datetime import date, datetime, time, timedelta
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from clinic.models import Appointment, Patient
from clinic.views.public import _dentist_status

from .base import ClinicTestCase, upcoming

MON, TUE, SUN = 0, 1, 6


class PublicPagesTests(ClinicTestCase):
    def test_marketing_pages_render(self):
        for name in ("home", "services", "team", "book", "manage_booking"):
            with self.subTest(page=name):
                response = self.client.get(reverse(f"clinic:{name}"))
                self.assertEqual(response.status_code, 200)

    def test_home_lists_services_and_team(self):
        response = self.client.get(reverse("clinic:home"))
        self.assertContains(response, "Check-up &amp; Clean")
        self.assertContains(response, "Dr. Amara Okafor")

    def test_book_page_prefills_from_query_string(self):
        url = reverse("clinic:book") + f"?service={self.checkup.slug}&dentist={self.okafor.pk}"
        response = self.client.get(url)
        self.assertEqual(response.context["selected"]["service"], str(self.checkup.pk))
        self.assertEqual(response.context["selected"]["dentist"], str(self.okafor.pk))

    def test_home_has_the_interactive_sections(self):
        response = self.client.get(reverse("clinic:home"))
        for marker in ("data-tabs", "data-compare", "data-quotes", "data-gallery", "data-faq-search", 'id="clinic-clock"'):
            with self.subTest(marker=marker):
                self.assertContains(response, marker)

    def test_home_explorer_has_a_tab_per_category_in_use(self):
        response = self.client.get(reverse("clinic:home"))
        keys = [group["key"] for group in response.context["treatment_groups"]]
        self.assertEqual(keys, ["preventive", "restorative"])
        self.assertContains(response, 'id="tx-restorative"')

    def test_faq_answers_follow_the_booking_settings(self):
        with self.settings(ONLINE_CANCEL_CUTOFF_HOURS=4):
            response = self.client.get(reverse("clinic:home"))
        self.assertContains(response, "up to 4 hours before your appointment")

    def test_services_page_groups_and_filters_by_category(self):
        response = self.client.get(reverse("clinic:services"))
        self.assertContains(response, 'id="restorative"')
        self.assertContains(response, 'data-filter="restorative"')
        self.assertContains(response, 'data-search="root canal treatment')

    def test_team_page_lists_who_is_in_each_day(self):
        response = self.client.get(reverse("clinic:team"))
        self.assertContains(response, 'name="whos-in-day"', count=7)
        self.assertContains(response, 'data-days="1,2,3,4,5"')

    def test_favicon_redirects_to_svg(self):
        response = self.client.get("/favicon.ico")
        self.assertEqual(response.status_code, 301)
        self.assertTrue(response["Location"].endswith("favicon.svg"))


class DeployLayoutTests(SimpleTestCase):
    def test_no_folder_is_named_public(self):
        """Vercel serves public/ folders from its CDN and leaves them out of the Python
        function, so templates in one exist locally but are missing in production."""
        root = Path(settings.BASE_DIR)
        offenders = [
            str(path.relative_to(root))
            for top in ("clinic", "config", "templates", "static")
            for path in (root / top).rglob("*")
            if path.is_dir() and path.name.lower() == "public"
        ]
        self.assertEqual(offenders, [])


class BookingSlotsTests(ClinicTestCase):
    url = reverse("clinic:booking_slots")

    def test_returns_free_times(self):
        day = upcoming(MON)
        data = self.client.get(self.url, {"service": self.checkup.pk, "date": day.isoformat()}).json()
        self.assertTrue(data["open"])
        self.assertEqual(data["date"], day.isoformat())
        self.assertEqual(data["slots"][0]["time"], "09:00")
        self.assertEqual(data["slots"][0]["label"], "9:00 AM")
        self.assertEqual(data["slots"][0]["dentists"], [self.okafor.pk])

    def test_closed_day_points_to_next_opening(self):
        sunday = upcoming(SUN)
        data = self.client.get(self.url, {"service": self.checkup.pk, "date": sunday.isoformat()}).json()
        self.assertFalse(data["open"])
        self.assertEqual(data["slots"], [])
        self.assertEqual(data["next_available"]["date"], (sunday + timedelta(days=1)).isoformat())

    def test_past_days_have_no_slots(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        data = self.client.get(self.url, {"service": self.checkup.pk, "date": yesterday.isoformat()}).json()
        self.assertEqual(data["slots"], [])

    def test_bad_parameters(self):
        day = upcoming(MON).isoformat()
        self.assertEqual(self.client.get(self.url, {"service": "x", "date": day}).status_code, 400)
        self.assertEqual(self.client.get(self.url, {"service": self.checkup.pk, "date": "soon"}).status_code, 400)
        self.assertEqual(
            self.client.get(self.url, {"service": self.checkup.pk, "date": day, "dentist": 999}).status_code, 400
        )


class OnlineBookingTests(ClinicTestCase):
    url = reverse("clinic:book")

    def booking_data(self, **overrides):
        data = {
            "service": self.checkup.pk,
            "dentist": str(self.okafor.pk),
            "date": upcoming(MON).isoformat(),
            "time": "09:00",
            "first_name": "Noah",
            "last_name": "Fischer",
            "email": "Noah@Example.com",
            "phone": "+1 415 555 0199",
            "notes": "Sensitive lower left molar.",
            "consent": "on",
            "website": "",
        }
        data.update(overrides)
        return data

    def test_booking_creates_patient_and_pending_appointment(self):
        response = self.client.post(self.url, self.booking_data())
        appt = Appointment.objects.get()
        self.assertRedirects(response, reverse("clinic:booking_confirmed", args=[appt.reference]))
        self.assertEqual(appt.status, Appointment.Status.PENDING)
        self.assertEqual(appt.channel, Appointment.Channel.ONLINE)
        self.assertEqual(appt.dentist, self.okafor)
        self.assertEqual(appt.start_time, time(9, 0))
        self.assertEqual(appt.end_time, time(9, 45))
        self.assertEqual(appt.reason, "Sensitive lower left molar.")
        self.assertEqual(appt.patient.email, "noah@example.com")
        self.assertEqual(appt.patient.source, Patient.Source.ONLINE)

        confirmed = self.client.get(response["Location"])
        self.assertContains(confirmed, appt.reference)

        ics = self.client.get(reverse("clinic:booking_ics", args=[appt.reference]))
        self.assertEqual(ics.status_code, 200)
        self.assertTrue(ics["Content-Type"].startswith("text/calendar"))
        body = ics.content.decode()
        self.assertIn("BEGIN:VEVENT", body)
        self.assertIn(f"UID:{appt.reference}@", body)

    def test_returning_patient_is_matched_not_duplicated(self):
        data = self.booking_data(first_name="sarah", last_name="MILES", email="SARAH@example.com")
        self.client.post(self.url, data)
        self.assertEqual(Patient.objects.count(), 1)
        self.assertEqual(Appointment.objects.get().patient, self.patient)

    def test_any_dentist_goes_to_the_least_busy(self):
        day = upcoming(TUE)
        self.book(day=day, start=time(14, 0), dentist=self.okafor)
        self.client.post(self.url, self.booking_data(dentist="any", date=day.isoformat()))
        booked = Appointment.objects.get(channel=Appointment.Channel.ONLINE)
        self.assertEqual(booked.dentist, self.bennett)

    def test_taken_time_is_rejected(self):
        self.book(day=upcoming(MON), start=time(9, 0))
        response = self.client.post(self.url, self.booking_data())
        self.assertEqual(response.status_code, 200)
        self.assertIn("time", response.context["form"].errors)
        self.assertEqual(Appointment.objects.count(), 1)

    def test_past_date_is_rejected(self):
        past = (timezone.localdate() - timedelta(days=7)).isoformat()
        response = self.client.post(self.url, self.booking_data(date=past))
        self.assertIn("date", response.context["form"].errors)
        self.assertFalse(Appointment.objects.exists())

    def test_dentist_must_offer_the_treatment(self):
        response = self.client.post(
            self.url, self.booking_data(service=self.root_canal.pk, dentist=str(self.bennett.pk), date=upcoming(TUE).isoformat())
        )
        self.assertIn("dentist", response.context["form"].errors)
        self.assertFalse(Appointment.objects.exists())

    def test_consent_is_required(self):
        data = self.booking_data()
        del data["consent"]
        response = self.client.post(self.url, data)
        self.assertIn("consent", response.context["form"].errors)

    def test_honeypot_blocks_bots(self):
        response = self.client.post(self.url, self.booking_data(website="https://spam.example"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Appointment.objects.exists())

    def test_confirmation_needs_the_same_browser(self):
        appt = self.book(day=upcoming(MON), start=time(9, 0))
        response = self.client.get(reverse("clinic:booking_confirmed", args=[appt.reference]))
        self.assertRedirects(response, reverse("clinic:manage_booking"))
        self.assertEqual(self.client.get(reverse("clinic:booking_ics", args=[appt.reference])).status_code, 404)


class ManageBookingTests(ClinicTestCase):
    url = reverse("clinic:manage_booking")

    def test_lookup_with_reference_and_email(self):
        appt = self.book(day=upcoming(MON), start=time(9, 0))
        code = appt.reference.removeprefix("IO-").lower()  # forgiving about case and prefix
        response = self.client.post(self.url, {"reference": code, "email": "SARAH@example.com"})
        detail = reverse("clinic:manage_booking_detail", args=[appt.reference])
        self.assertRedirects(response, detail)
        self.assertContains(self.client.get(detail), appt.reference)

    def test_wrong_email_is_rejected(self):
        appt = self.book(day=upcoming(MON), start=time(9, 0))
        response = self.client.post(self.url, {"reference": appt.reference, "email": "someone@example.com"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].non_field_errors())
        detail = reverse("clinic:manage_booking_detail", args=[appt.reference])
        self.assertRedirects(self.client.get(detail), self.url)

    def test_patient_can_cancel_online(self):
        appt = self.book(day=upcoming(MON), start=time(9, 0))
        self.client.post(self.url, {"reference": appt.reference, "email": self.patient.email})
        detail = reverse("clinic:manage_booking_detail", args=[appt.reference])
        self.client.post(detail, {"action": "cancel"})
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.CANCELLED)
        self.assertIsNotNone(appt.status_changed_at)

    def test_past_appointments_cannot_be_cancelled_online(self):
        appt = self.book(day=timezone.localdate() - timedelta(days=2), start=time(9, 0))
        self.client.post(self.url, {"reference": appt.reference, "email": self.patient.email})
        self.client.post(reverse("clinic:manage_booking_detail", args=[appt.reference]), {"action": "cancel"})
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.CONFIRMED)


class DentistStatusTests(ClinicTestCase):
    """Okafor works Monday to Friday, Bennett Tuesday to Saturday, both 9 to 5."""

    monday = date(2026, 12, 7)

    def at(self, day, hour):
        return timezone.make_aware(datetime.combine(day, time(hour)))

    def test_through_a_working_day(self):
        self.assertEqual(_dentist_status(self.okafor, self.at(self.monday, 8)), ("later", "In today from 9:00 AM"))
        self.assertEqual(_dentist_status(self.okafor, self.at(self.monday, 10)), ("in", "In today until 5:00 PM"))
        self.assertEqual(_dentist_status(self.okafor, self.at(self.monday, 17)), ("off", "Back tomorrow"))

    def test_day_off_names_the_next_working_day(self):
        self.assertEqual(_dentist_status(self.bennett, self.at(self.monday, 10)), ("off", "Back tomorrow"))
        friday = self.monday + timedelta(days=4)
        self.assertEqual(_dentist_status(self.okafor, self.at(friday, 18)), ("off", "Back on Monday"))
