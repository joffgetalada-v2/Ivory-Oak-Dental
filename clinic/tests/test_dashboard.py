import csv
import io
from datetime import date, datetime, time, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from clinic.demo import seed_demo
from clinic.models import Appointment, Dentist, Patient, Service

from .base import ClinicTestCase, upcoming

MON, TUE, SUN = 0, 1, 6
FETCH = {"HTTP_X_REQUESTED_WITH": "fetch"}


class AccessTests(ClinicTestCase):
    def test_dashboard_requires_login(self):
        appt = self.book(day=upcoming(MON), start=time(9, 0))
        urls = [
            reverse("clinic:dashboard"),
            reverse("clinic:patient_list"),
            reverse("clinic:patient_create"),
            reverse("clinic:patient_export"),
            reverse("clinic:patient_detail", args=[self.patient.pk]),
            reverse("clinic:appointment_list"),
            reverse("clinic:appointment_detail", args=[appt.pk]),
            reverse("clinic:calendar"),
            reverse("clinic:staff_slots"),
            reverse("clinic:dentist_list"),
            reverse("clinic:service_list"),
        ]
        login = reverse("clinic:login")
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response["Location"].startswith(login))

    def test_login_with_password(self):
        response = self.client.post(reverse("clinic:login"), {"username": "frontdesk", "password": "pw-12345"})
        self.assertRedirects(response, reverse("clinic:dashboard"))

    def test_every_page_renders_for_staff(self):
        appt = self.book(day=upcoming(MON), start=time(9, 0))
        self.login()
        urls = [
            reverse("clinic:dashboard"),
            reverse("clinic:patient_list"),
            reverse("clinic:patient_create"),
            reverse("clinic:patient_detail", args=[self.patient.pk]),
            reverse("clinic:patient_update", args=[self.patient.pk]),
            reverse("clinic:patient_delete", args=[self.patient.pk]),
            reverse("clinic:appointment_list"),
            reverse("clinic:appointment_create"),
            reverse("clinic:appointment_detail", args=[appt.pk]),
            reverse("clinic:appointment_update", args=[appt.pk]),
            reverse("clinic:appointment_delete", args=[appt.pk]),
            reverse("clinic:calendar"),
            reverse("clinic:calendar") + f"?view=week&date={appt.date:%Y-%m-%d}",
            reverse("clinic:calendar") + f"?date={appt.date:%Y-%m-%d}&dentist={self.okafor.pk}",
            reverse("clinic:dentist_list"),
            reverse("clinic:dentist_create"),
            reverse("clinic:dentist_update", args=[self.okafor.pk]),
            reverse("clinic:service_list"),
            reverse("clinic:service_create"),
            reverse("clinic:service_update", args=[self.checkup.pk]),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)


class PatientTests(ClinicTestCase):
    def setUp(self):
        self.login()

    def patient_data(self, **overrides):
        data = {
            "first_name": "Priya",
            "last_name": "Natarajan",
            "date_of_birth": "1990-04-12",
            "gender": "female",
            "phone": "(415) 555-0142",
            "email": " Priya@Example.com ",
            "address": "12 Mint Street",
            "preferred_dentist": self.okafor.pk,
            "source": "referral",
            "insurance_provider": "Delta Dental",
            "insurance_member_id": "DD-99812",
            "allergies": "Penicillin",
            "medical_notes": "",
        }
        data.update(overrides)
        return data

    def test_create_patient(self):
        response = self.client.post(reverse("clinic:patient_create"), self.patient_data())
        patient = Patient.objects.get(last_name="Natarajan")
        self.assertRedirects(response, patient.get_absolute_url())
        self.assertEqual(patient.email, "priya@example.com")
        self.assertEqual(patient.preferred_dentist, self.okafor)

    def test_create_and_book(self):
        response = self.client.post(reverse("clinic:patient_create"), {**self.patient_data(), "then": "book"})
        patient = Patient.objects.get(last_name="Natarajan")
        self.assertRedirects(response, f"{reverse('clinic:appointment_create')}?patient={patient.pk}")

    def test_create_validates(self):
        response = self.client.post(
            reverse("clinic:patient_create"),
            self.patient_data(phone="", date_of_birth=(timezone.localdate() + timedelta(days=3)).isoformat()),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("phone", response.context["form"].errors)
        self.assertIn("date_of_birth", response.context["form"].errors)
        self.assertEqual(Patient.objects.count(), 1)

    def test_edit_patient(self):
        url = reverse("clinic:patient_update", args=[self.patient.pk])
        response = self.client.post(url, self.patient_data(first_name="Sarah", last_name="Miles-Hart"))
        self.assertRedirects(response, self.patient.get_absolute_url())
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.last_name, "Miles-Hart")
        self.assertEqual(self.patient.allergies, "Penicillin")

    def test_archive_cancels_upcoming_and_restore(self):
        upcoming_visit = self.book(day=upcoming(MON), start=time(9, 0))
        past_visit = self.book(
            day=timezone.localdate() - timedelta(days=10), start=time(9, 0), status=Appointment.Status.COMPLETED
        )
        url = reverse("clinic:patient_archive", args=[self.patient.pk])
        self.assertEqual(self.client.get(url).status_code, 405)

        response = self.client.post(url, {"next": reverse("clinic:patient_list")})
        self.assertRedirects(response, reverse("clinic:patient_list"))
        self.patient.refresh_from_db()
        upcoming_visit.refresh_from_db()
        past_visit.refresh_from_db()
        self.assertTrue(self.patient.is_archived)
        self.assertEqual(upcoming_visit.status, Appointment.Status.CANCELLED)
        self.assertEqual(past_visit.status, Appointment.Status.COMPLETED)

        self.client.post(url)
        self.patient.refresh_from_db()
        self.assertFalse(self.patient.is_archived)
        self.assertIsNone(self.patient.archived_at)

    def test_archive_ignores_unsafe_next(self):
        url = reverse("clinic:patient_archive", args=[self.patient.pk])
        response = self.client.post(url, {"next": "https://evil.example/phish"})
        self.assertRedirects(response, self.patient.get_absolute_url())

    def test_delete_removes_history(self):
        self.book(day=upcoming(MON), start=time(9, 0))
        url = reverse("clinic:patient_delete", args=[self.patient.pk])
        self.assertEqual(self.client.get(url).context["appointment_count"], 1)
        response = self.client.post(url)
        self.assertRedirects(response, reverse("clinic:patient_list"))
        self.assertFalse(Patient.objects.exists())
        self.assertFalse(Appointment.objects.exists())

    def test_search_and_filters(self):
        Patient.objects.create(first_name="Tom", last_name="Baker", phone="555-0101", is_archived=True)
        Patient.objects.create(first_name="Ana", last_name="Lopez", phone="555-0102", email="ana@lopez.example")
        url = reverse("clinic:patient_list")

        def names(params):
            return [p.full_name for p in self.client.get(url, params).context["patients"]]

        self.assertEqual(names({}), ["Ana Lopez", "Sarah Miles"])
        self.assertEqual(names({"q": "sarah mil"}), ["Sarah Miles"])
        self.assertEqual(names({"q": "lopez.example"}), ["Ana Lopez"])
        self.assertEqual(names({"q": self.patient.code}), ["Sarah Miles"])
        self.assertEqual(names({"status": "archived"}), ["Tom Baker"])
        self.assertEqual(len(names({"status": "all"})), 3)

    def test_live_search_returns_only_the_results(self):
        response = self.client.get(reverse("clinic:patient_list"), {"q": "Miles", "partial": "1"})
        self.assertContains(response, "Sarah")
        self.assertNotContains(response, "<html")

    def test_csv_export(self):
        Patient.objects.create(first_name="Ana", last_name="Lopez", phone="555-0102")
        response = self.client.get(reverse("clinic:patient_export"), {"q": "Miles"})
        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertIn("attachment;", response["Content-Disposition"])
        rows = list(csv.reader(io.StringIO(response.content.decode())))
        self.assertEqual(rows[0][:3], ["Patient ID", "First name", "Last name"])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][:3], [self.patient.code, "Sarah", "Miles"])


class AppointmentTests(ClinicTestCase):
    def setUp(self):
        self.login()

    def appointment_data(self, **overrides):
        data = {
            "patient": self.patient.pk,
            "service": self.checkup.pk,
            "dentist": self.okafor.pk,
            "date": upcoming(MON).isoformat(),
            "start_time": "10:00",
            "end_time": "",
            "status": "confirmed",
            "channel": "phone",
            "reason": "Six-month check-up",
            "internal_notes": "",
        }
        data.update(overrides)
        return data

    def test_create_appointment(self):
        response = self.client.post(reverse("clinic:appointment_create"), self.appointment_data())
        appt = Appointment.objects.get()
        self.assertRedirects(response, appt.get_absolute_url())
        self.assertEqual(appt.end_time, time(10, 45))
        self.assertEqual(appt.created_by, self.staff)
        self.assertIsNotNone(appt.status_changed_at)

    def test_create_form_prefills_from_calendar(self):
        day = upcoming(MON)
        url = reverse("clinic:appointment_create")
        response = self.client.get(url, {"date": day.isoformat(), "time": "14:30", "dentist": self.okafor.pk})
        initial = response.context["form"].initial
        self.assertEqual(initial["date"], day)
        self.assertEqual(initial["start_time"], time(14, 30))
        self.assertEqual(initial["dentist"], self.okafor.pk)

    def test_double_booking_is_refused(self):
        self.book(day=upcoming(MON), start=time(10, 15))
        response = self.client.post(reverse("clinic:appointment_create"), self.appointment_data())
        self.assertEqual(response.status_code, 200)
        errors = " ".join(response.context["form"].non_field_errors())
        self.assertIn("already booked", errors)
        self.assertEqual(Appointment.objects.count(), 1)

    def test_cancelled_appointments_skip_the_overlap_check(self):
        self.book(day=upcoming(MON), start=time(10, 0))
        self.client.post(reverse("clinic:appointment_create"), self.appointment_data(status="cancelled"))
        self.assertEqual(Appointment.objects.count(), 2)

    def test_custom_end_time_and_edit(self):
        appt = self.book(day=upcoming(MON), start=time(9, 0))
        url = reverse("clinic:appointment_update", args=[appt.pk])
        response = self.client.post(url, self.appointment_data(start_time="09:00", end_time="10:00"))
        self.assertRedirects(response, appt.get_absolute_url())
        appt.refresh_from_db()
        self.assertEqual(appt.end_time, time(10, 0))

    def test_status_quick_action_json(self):
        appt = self.book(day=upcoming(MON), start=time(9, 0), status=Appointment.Status.PENDING)
        url = reverse("clinic:appointment_status", args=[appt.pk])
        response = self.client.post(url, {"status": "confirmed"}, **FETCH)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "ok": True,
                "message": "Sarah Miles: confirmed.",
                "status": "confirmed",
                "label": "Confirmed",
                "tone": "teal",
            },
        )
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.CONFIRMED)

    def test_status_rejects_unknown_values(self):
        appt = self.book(day=upcoming(MON), start=time(9, 0))
        url = reverse("clinic:appointment_status", args=[appt.pk])
        response = self.client.post(url, {"status": "teleported"}, **FETCH)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])

    def test_restoring_into_a_taken_slot_is_refused(self):
        day = upcoming(MON)
        cancelled = self.book(day=day, start=time(9, 0), status=Appointment.Status.CANCELLED)
        other = Patient.objects.create(first_name="Ana", last_name="Lopez", phone="555-0102")
        self.book(day=day, start=time(9, 0), patient=other)
        url = reverse("clinic:appointment_status", args=[cancelled.pk])
        response = self.client.post(url, {"status": "confirmed"}, HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("already booked", response.json()["message"])
        cancelled.refresh_from_db()
        self.assertEqual(cancelled.status, Appointment.Status.CANCELLED)

    def test_status_form_post_redirects_back(self):
        appt = self.book(day=upcoming(MON), start=time(9, 0))
        url = reverse("clinic:appointment_status", args=[appt.pk])
        response = self.client.post(url, {"status": "checked_in", "next": reverse("clinic:dashboard")})
        self.assertRedirects(response, reverse("clinic:dashboard"))
        response = self.client.post(url, {"status": "completed", "next": "//evil.example/"})
        self.assertRedirects(response, appt.get_absolute_url())

    def test_delete_appointment(self):
        appt = self.book(day=upcoming(MON), start=time(9, 0))
        response = self.client.post(reverse("clinic:appointment_delete", args=[appt.pk]))
        self.assertRedirects(response, reverse("clinic:appointment_list"))
        self.assertFalse(Appointment.objects.exists())

    def test_list_tabs_and_filters(self):
        today = timezone.localdate()
        future = self.book(day=upcoming(MON), start=time(9, 0))
        past = self.book(day=today - timedelta(days=5), start=time(9, 0), status=Appointment.Status.COMPLETED)
        url = reverse("clinic:appointment_list")

        def refs(params):
            return [a.reference for a in self.client.get(url, params).context["appointments"]]

        self.assertEqual(refs({}), [future.reference])
        self.assertEqual(refs({"tab": "past"}), [past.reference])
        self.assertEqual(refs({"tab": "all"}), [future.reference, past.reference])
        self.assertEqual(refs({"tab": "all", "status": "completed"}), [past.reference])
        partial = self.client.get(url, {"tab": "all", "partial": "1"})
        self.assertNotContains(partial, "<html")

    def test_calendar_places_appointments(self):
        appt = self.book(day=upcoming(MON), start=time(9, 0))
        response = self.client.get(reverse("clinic:calendar"), {"date": appt.date.isoformat()})
        self.assertContains(response, appt.patient.full_name)
        week = self.client.get(reverse("clinic:calendar"), {"date": appt.date.isoformat(), "view": "week"})
        self.assertContains(week, appt.patient.full_name)


class StaffSlotsTests(ClinicTestCase):
    url = reverse("clinic:staff_slots")

    def setUp(self):
        self.login()

    def get(self, **params):
        query = {"service": self.checkup.pk, "dentist": self.okafor.pk, **params}
        return self.client.get(self.url, query).json()

    def test_lists_free_times(self):
        self.book(day=upcoming(MON), start=time(9, 0))
        data = self.get(date=upcoming(MON).isoformat())
        times = [s["time"] for s in data["slots"]]
        self.assertNotIn("09:00", times)
        self.assertIn("09:45", times)
        self.assertEqual(data["message"], "")

    def test_exclude_lets_an_appointment_keep_its_slot(self):
        appt = self.book(day=upcoming(MON), start=time(9, 0))
        data = self.get(date=appt.date.isoformat(), exclude=appt.pk)
        self.assertIn("09:00", [s["time"] for s in data["slots"]])

    def test_explains_empty_days(self):
        self.assertIn("closed", self.get(date=upcoming(SUN).isoformat())["message"])
        saturday = upcoming(5).isoformat()
        self.assertIn("doesn't work", self.get(date=saturday)["message"])
        self.assertIn("Choose a date", self.get(date="")["message"])
        self.assertIn("Choose a treatment", self.client.get(self.url, {"date": saturday}).json()["message"])


class TeamAndServiceTests(ClinicTestCase):
    def setUp(self):
        self.login()

    def test_add_dentist(self):
        data = {
            "first_name": "Mei",
            "last_name": "Tan",
            "credentials": "DDS",
            "title": "Pediatric Dentist",
            "email": "mei@example.com",
            "phone": "(415) 555-0177",
            "working_days": ["0", "2", "4"],
            "start_time": "09:00",
            "end_time": "15:00",
            "years_experience": "8",
            "color": "#7A5FA8",
            "services": [self.checkup.pk],
            "bio": "",
            "is_active": "on",
        }
        response = self.client.post(reverse("clinic:dentist_create"), data)
        self.assertRedirects(response, reverse("clinic:dentist_list"))
        tan = Dentist.objects.get(last_name="Tan")
        self.assertEqual(tan.working_days, "0,2,4")
        self.assertEqual(list(tan.services.all()), [self.checkup])

    def test_dentist_needs_a_working_day(self):
        response = self.client.post(
            reverse("clinic:dentist_create"),
            {"first_name": "Mei", "last_name": "Tan", "title": "Pediatric", "start_time": "09:00",
             "end_time": "15:00", "years_experience": "8", "color": "#7A5FA8"},
        )
        self.assertIn("working_days", response.context["form"].errors)

    def test_add_service(self):
        data = {
            "name": "Night Guard",
            "category": "restorative",
            "duration_minutes": "30",
            "price": "350",
            "summary": "Custom guard for teeth grinding.",
            "description": "",
            "display_order": "5",
            "is_active": "on",
        }
        response = self.client.post(reverse("clinic:service_create"), data)
        self.assertRedirects(response, reverse("clinic:service_list"))
        self.assertEqual(Service.objects.get(name="Night Guard").slug, "night-guard")


class DemoAndOpsTests(ClinicTestCase):
    def test_demo_login(self):
        self.assertEqual(self.client.get(reverse("clinic:demo_login")).status_code, 405)
        response = self.client.post(reverse("clinic:demo_login"))
        self.assertRedirects(response, reverse("clinic:dashboard"))
        user = get_user_model().objects.get(username="demo")
        self.assertTrue(user.check_password("demo12345"))

    @override_settings(DEMO_MODE=False)
    def test_demo_login_disabled_outside_demo_mode(self):
        self.assertEqual(self.client.post(reverse("clinic:demo_login")).status_code, 404)

    def test_demo_reset_reseeds(self):
        self.login()
        response = self.client.post(reverse("clinic:demo_reset"))
        self.assertRedirects(response, reverse("clinic:dashboard"))
        self.assertGreater(Patient.objects.count(), 100)
        self.assertFalse(Patient.objects.filter(email="sarah@example.com").exists())

    @override_settings(CRON_SECRET="s3cret")
    def test_cron_reset_needs_the_secret(self):
        url = reverse("clinic:cron_reset_demo")
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.get(url, HTTP_AUTHORIZATION="Bearer nope").status_code, 401)
        self.assertEqual(self.client.get(url, HTTP_USER_AGENT="vercel-cron/1.0").status_code, 401)
        stats = {"services": 1, "dentists": 1, "patients": 2, "appointments": 3}
        with mock.patch("clinic.views.dashboard.seed_demo", return_value=stats) as seed:
            response = self.client.get(url, HTTP_AUTHORIZATION="Bearer s3cret")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"ok": True, **stats})
        seed.assert_called_once()

    @override_settings(CRON_SECRET="")
    def test_cron_reset_without_a_secret_takes_only_vercel_cron(self):
        url = reverse("clinic:cron_reset_demo")
        with mock.patch("clinic.views.dashboard.seed_demo", return_value={"patients": 2}) as seed:
            self.assertEqual(self.client.get(url).status_code, 401)
            self.assertEqual(self.client.get(url, HTTP_AUTHORIZATION="Bearer ").status_code, 401)
            seed.assert_not_called()
            response = self.client.get(url, HTTP_USER_AGENT="vercel-cron/1.0")
        self.assertEqual(response.json(), {"ok": True, "patients": 2})
        seed.assert_called_once()

    @override_settings(CRON_SECRET="")
    def test_cron_reset_without_a_secret_refreshes_the_demo_once_a_day(self):
        url = reverse("clinic:cron_reset_demo")
        tz = timezone.get_current_timezone()
        unfinished = Appointment.objects.filter(
            date__lt=date(2026, 12, 25), status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED]
        )
        with mock.patch("django.utils.timezone.now", return_value=datetime(2026, 12, 19, 20, 52, tzinfo=tz)):
            seed_demo()
        self.assertTrue(unfinished.exists())
        with mock.patch("django.utils.timezone.now", return_value=datetime(2026, 12, 25, 3, 10, tzinfo=tz)):
            first = self.client.get(url, HTTP_USER_AGENT="vercel-cron/1.0").json()
            self.assertGreater(first["appointments"], 300)
            self.assertFalse(unfinished.exists(), "past visits must not stay pending or confirmed")
            kept = Patient.objects.create(first_name="Booked", last_name="Later", phone="(415) 555-0126")
            second = self.client.get(url, HTTP_USER_AGENT="vercel-cron/1.0").json()
        self.assertEqual(second["ok"], True)
        self.assertIn("skipped", second)
        self.assertTrue(Patient.objects.filter(pk=kept.pk).exists())

    @override_settings(CRON_SECRET="", DEMO_MODE=False)
    def test_cron_reset_never_runs_outside_demo_mode(self):
        with mock.patch("clinic.views.dashboard.seed_demo") as seed:
            response = self.client.get(reverse("clinic:cron_reset_demo"), HTTP_USER_AGENT="vercel-cron/1.0")
        self.assertEqual(response.status_code, 401)
        seed.assert_not_called()

    def test_healthz(self):
        data = self.client.get(reverse("clinic:healthz")).json()
        self.assertEqual(data["ok"], True)
        self.assertEqual(data["patients"], 1)
