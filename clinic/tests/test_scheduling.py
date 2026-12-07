from datetime import date, datetime, time
from types import SimpleNamespace

from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from clinic import scheduling
from clinic.models import Appointment

from .base import ClinicTestCase, upcoming

MON, TUE, SAT, SUN = 0, 1, 5, 6


class TimeHelperTests(SimpleTestCase):
    def test_minutes_round_trip(self):
        self.assertEqual(scheduling.to_minutes(time(9, 15)), 555)
        self.assertEqual(scheduling.from_minutes(555), time(9, 15))

    def test_time_label(self):
        self.assertEqual(scheduling.time_label(9 * 60), "9:00 AM")
        self.assertEqual(scheduling.time_label(12 * 60 + 30), "12:30 PM")
        self.assertEqual(scheduling.time_label(13 * 60 + 5), "1:05 PM")

    def test_round_up(self):
        self.assertEqual(scheduling.round_up(541, 15), 555)
        self.assertEqual(scheduling.round_up(555, 15), 555)

    def test_subtract_intervals_splits_around_blocks(self):
        result = scheduling.subtract_intervals([(540, 1080)], [(720, 780), (1000, 1100)])
        self.assertEqual(result, [(540, 720), (780, 1000)])

    def test_layout_events_shares_width_between_overlaps(self):
        def appt(start, end):
            return SimpleNamespace(start_time=time(*start), end_time=time(*end))

        a, b, c = appt((9, 0), (10, 0)), appt((9, 30), (10, 30)), appt((11, 0), (11, 30))
        events = scheduling.layout_events([a, b, c], 9 * 60, 12 * 60)
        by_appt = {id(ev["appt"]): ev for ev in events}
        self.assertEqual(by_appt[id(a)]["width"], 50)
        self.assertEqual(by_appt[id(b)]["left"], 50)
        self.assertEqual(by_appt[id(c)]["width"], 100)
        self.assertTrue(by_appt[id(c)]["compact"])
        self.assertEqual(by_appt[id(a)]["top"], 0)


class AvailabilityTests(ClinicTestCase):
    def test_closed_on_sunday(self):
        self.assertEqual(scheduling.available_slots(self.checkup, upcoming(SUN)), [])

    def test_lunch_break_and_working_hours(self):
        day = upcoming(MON)
        times = [s["time"] for s in scheduling.available_slots(self.checkup, day, self.okafor)]
        self.assertEqual(times[0], "09:00")
        self.assertIn("11:15", times)  # 11:15-12:00 still fits before lunch
        self.assertNotIn("11:30", times)  # would run into the lunch break
        self.assertNotIn("12:00", times)
        self.assertIn("13:00", times)
        self.assertEqual(times[-1], "16:15")  # Dr Okafor finishes at 5 PM

    def test_existing_booking_blocks_overlapping_starts(self):
        day = upcoming(MON)
        self.book(day=day, start=time(10, 0))  # 10:00-10:45
        times = [s["time"] for s in scheduling.available_slots(self.checkup, day, self.okafor)]
        for blocked in ("09:30", "09:45", "10:00", "10:30"):
            self.assertNotIn(blocked, times)
        self.assertIn("09:15", times)
        self.assertIn("10:45", times)

    def test_cancelled_booking_frees_the_time(self):
        day = upcoming(MON)
        self.book(day=day, start=time(10, 0), status=Appointment.Status.CANCELLED)
        times = [s["time"] for s in scheduling.available_slots(self.checkup, day, self.okafor)]
        self.assertIn("10:00", times)

    def test_any_dentist_lists_who_is_free(self):
        day = upcoming(TUE)  # both dentists work on Tuesdays
        self.book(day=day, start=time(9, 0), dentist=self.okafor)
        slots = {s["time"]: s["dentists"] for s in scheduling.available_slots(self.checkup, day)}
        self.assertEqual(slots["09:00"], [self.bennett.pk])
        self.assertCountEqual(slots["14:00"], [self.okafor.pk, self.bennett.pk])

    def test_only_dentists_offering_the_service(self):
        day = upcoming(SAT)  # only Dr Bennett works Saturdays, and he doesn't do root canals
        self.assertEqual(scheduling.available_slots(self.root_canal, day), [])
        self.assertTrue(scheduling.available_slots(self.checkup, day))

    def test_saturday_hours_are_shorter(self):
        times = [s["time"] for s in scheduling.available_slots(self.checkup, upcoming(SAT), self.bennett)]
        self.assertEqual(times[-1], "12:15")

    def test_pick_dentist_prefers_least_busy(self):
        day = upcoming(TUE)
        self.book(day=day, start=time(9, 0), dentist=self.okafor)
        self.assertEqual(scheduling.pick_dentist([self.okafor.pk, self.bennett.pk], day), self.bennett.pk)

    def test_online_earliest(self):
        self.assertIsNone(scheduling.online_earliest(upcoming(MON)))


class CheckAppointmentTests(ClinicTestCase):
    def test_valid_booking_has_no_problems(self):
        problems = scheduling.check_appointment(
            dentist=self.okafor, service=self.checkup, day=upcoming(MON), start=time(9, 0)
        )
        self.assertEqual(problems, [])

    def test_double_booking_is_reported(self):
        day = upcoming(MON)
        self.book(day=day, start=time(9, 0))
        problems = scheduling.check_appointment(
            dentist=self.okafor, service=self.checkup, day=day, start=time(9, 30)
        )
        self.assertTrue(any("already booked" in p for p in problems))

    def test_dentist_day_off_and_service_mismatch(self):
        problems = scheduling.check_appointment(
            dentist=self.bennett, service=self.root_canal, day=upcoming(MON), start=time(9, 0)
        )
        self.assertTrue(any("does not offer" in p for p in problems))
        self.assertTrue(any("not working" in p for p in problems))

    def test_closed_day(self):
        problems = scheduling.check_appointment(
            dentist=self.okafor, service=self.checkup, day=upcoming(SUN), start=time(10, 0)
        )
        self.assertTrue(any("closed" in p for p in problems))

    def test_runs_into_lunch(self):
        problems = scheduling.check_appointment(
            dentist=self.okafor, service=self.root_canal, day=upcoming(MON), start=time(11, 0)
        )
        self.assertTrue(any("can be booked" in p for p in problems))

    def test_patient_cannot_be_in_two_places(self):
        day = upcoming(TUE)
        self.book(day=day, start=time(9, 0), dentist=self.okafor)
        problems = scheduling.check_appointment(
            dentist=self.bennett, service=self.checkup, day=day, start=time(9, 15), patient=self.patient
        )
        self.assertTrue(any("already has an appointment" in p for p in problems))

    def test_editing_an_appointment_ignores_itself(self):
        day = upcoming(MON)
        appt = self.book(day=day, start=time(9, 0))
        problems = scheduling.check_appointment(
            dentist=self.okafor, service=self.checkup, day=day, start=time(9, 15), exclude_id=appt.pk
        )
        self.assertEqual(problems, [])


HOURS = {day: ("09:00", "18:00") for day in range(5)} | {SAT: ("09:00", "13:00")}
MONDAY = date(2026, 12, 7)


def at(day, hour, minute=0):
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


@override_settings(CLINIC_OPENING_HOURS=HOURS)
class OpeningHoursTests(SimpleTestCase):
    def test_rows_group_days_with_the_same_hours(self):
        rows = scheduling.opening_rows(MONDAY)
        self.assertEqual([row["label"] for row in rows], ["Monday – Friday", "Saturday", "Sunday"])
        self.assertEqual([row["hours"] for row in rows], ["9:00 AM – 6:00 PM", "9:00 AM – 1:00 PM", "Closed"])
        self.assertEqual([row["is_today"] for row in rows], [True, False, False])

    def test_today_marks_its_own_row(self):
        rows = scheduling.opening_rows(date(2026, 12, 13))  # a Sunday
        self.assertEqual([row["is_today"] for row in rows], [False, False, True])

    def test_open_during_hours(self):
        self.assertEqual(scheduling.open_status(at(MONDAY, 10)), {"open": True, "text": "Open now · closes at 6:00 PM"})

    def test_before_opening(self):
        self.assertEqual(scheduling.open_status(at(MONDAY, 7, 30))["text"], "Closed now · opens today at 9:00 AM")

    def test_after_closing(self):
        status = scheduling.open_status(at(MONDAY, 18))
        self.assertFalse(status["open"])
        self.assertEqual(status["text"], "Closed now · opens tomorrow at 9:00 AM")

    def test_weekend_skips_to_monday(self):
        saturday = date(2026, 12, 12)
        self.assertEqual(scheduling.open_status(at(saturday, 14))["text"], "Closed now · opens Monday at 9:00 AM")
