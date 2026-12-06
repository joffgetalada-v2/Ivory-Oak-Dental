from datetime import date, datetime, timedelta

from django import forms
from django.conf import settings
from django.utils import timezone

from . import scheduling
from .models import WEEKDAY_CHOICES, Appointment, Dentist, Patient, Service, phone_validator


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, attrs=None):
        super().__init__(attrs=attrs, format="%Y-%m-%d")


class TimeInput(forms.TimeInput):
    input_type = "time"

    def __init__(self, attrs=None):
        attrs = {"step": settings.SLOT_STEP_MINUTES * 60, **(attrs or {})}
        super().__init__(attrs=attrs, format="%H:%M")


# ---------------------------------------------------------------------------
# Staff forms
# ---------------------------------------------------------------------------


class PatientForm(forms.ModelForm):
    class Meta:
        model = Patient
        fields = [
            "first_name", "last_name", "date_of_birth", "gender",
            "phone", "email", "address",
            "preferred_dentist", "source", "insurance_provider", "insurance_member_id",
            "allergies", "medical_notes",
        ]
        widgets = {
            "date_of_birth": DateInput(),
            "medical_notes": forms.Textarea(attrs={"rows": 4}),
            "address": forms.TextInput(attrs={"autocomplete": "street-address"}),
            "phone": forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
        }
        help_texts = {"allergies": "Shown as an alert wherever this patient appears."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["preferred_dentist"].queryset = Dentist.objects.filter(is_active=True)
        self.fields["preferred_dentist"].empty_label = "No preference"
        self.fields["date_of_birth"].widget.attrs["max"] = timezone.localdate().isoformat()

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class AppointmentForm(forms.ModelForm):
    end_time = forms.TimeField(
        required=False,
        widget=TimeInput(),
        help_text="Leave empty to use the treatment's standard length.",
    )

    class Meta:
        model = Appointment
        fields = [
            "patient", "service", "dentist", "date", "start_time", "end_time",
            "status", "channel", "reason", "internal_notes",
        ]
        widgets = {
            "date": DateInput(),
            "start_time": TimeInput(),
            "reason": forms.Textarea(attrs={"rows": 3}),
            "internal_notes": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {"start_time": "Start time", "channel": "Booked via"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        patients = Patient.objects.filter(is_archived=False)
        if self.instance.pk:
            patients = Patient.objects.filter(pk=self.instance.patient_id) | patients
        self.fields["patient"].queryset = patients.order_by("last_name", "first_name")
        self.fields["service"].queryset = Service.objects.filter(is_active=True) | Service.objects.filter(
            pk=self.instance.service_id or 0
        )
        self.fields["dentist"].queryset = Dentist.objects.filter(is_active=True) | Dentist.objects.filter(
            pk=self.instance.dentist_id or 0
        )
        self.fields["patient"].empty_label = "Choose a patient"
        self.fields["service"].empty_label = "Choose a treatment"
        self.fields["dentist"].empty_label = "Choose a dentist"
        self.fields["service"].label_from_instance = lambda s: f"{s.name} · {s.duration_minutes} min"
        self.fields["patient"].label_from_instance = lambda p: f"{p.last_name}, {p.first_name} · {p.code}"
        if self.instance.pk and self.instance.end_time:
            self.initial.setdefault("end_time", self.instance.end_time)

    def clean(self):
        data = super().clean()
        dentist, service, day, start = (data.get(k) for k in ("dentist", "service", "date", "start_time"))
        if not all([dentist, service, day, start]):
            return data
        end = data.get("end_time")
        if not end:
            end = scheduling.from_minutes(min(scheduling.to_minutes(start) + service.duration_minutes, 24 * 60 - 1))
            data["end_time"] = end
        if data.get("status") in Appointment.BLOCKING_STATUSES:
            for problem in scheduling.check_appointment(
                dentist=dentist,
                service=service,
                day=day,
                start=start,
                end=end,
                patient=data.get("patient"),
                exclude_id=self.instance.pk,
            ):
                self.add_error(None, problem)
        return data


class StatusForm(forms.Form):
    status = forms.ChoiceField(choices=Appointment.Status.choices)


class DentistForm(forms.ModelForm):
    working_days = forms.TypedMultipleChoiceField(
        choices=WEEKDAY_CHOICES, coerce=int, widget=forms.CheckboxSelectMultiple, label="Working days"
    )

    class Meta:
        model = Dentist
        fields = [
            "first_name", "last_name", "credentials", "title", "email", "phone",
            "working_days", "start_time", "end_time", "years_experience", "color",
            "services", "bio", "is_active",
        ]
        widgets = {
            "start_time": TimeInput(),
            "end_time": TimeInput(),
            "color": forms.TextInput(attrs={"type": "color"}),
            "services": forms.CheckboxSelectMultiple,
            "bio": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["working_days"] = self.instance.working_days_list if self.instance.pk else [0, 1, 2, 3, 4]
        self.fields["services"].queryset = Service.objects.all()

    def clean_working_days(self):
        days = self.cleaned_data["working_days"]
        if not days:
            raise forms.ValidationError("Choose at least one day.")
        return ",".join(str(d) for d in sorted(set(days)))


class ServiceForm(forms.ModelForm):
    duration_minutes = forms.TypedChoiceField(
        label="Duration",
        coerce=int,
        choices=[(m, f"{m} minutes") for m in range(15, 241, 15)],
    )

    class Meta:
        model = Service
        fields = [
            "name", "category", "duration_minutes", "price", "price_from",
            "summary", "description", "display_order", "is_active",
        ]
        widgets = {
            "summary": forms.TextInput(),
            "description": forms.Textarea(attrs={"rows": 4}),
            "price": forms.NumberInput(attrs={"step": "1", "min": "0"}),
        }


# ---------------------------------------------------------------------------
# Public forms
# ---------------------------------------------------------------------------


class BookingForm(forms.Form):
    service = forms.ModelChoiceField(
        queryset=Service.objects.filter(is_active=True),
        error_messages={"required": "Choose a treatment.", "invalid_choice": "Choose a treatment."},
    )
    dentist = forms.CharField(required=False)
    date = forms.DateField(error_messages={"required": "Choose a date."})
    time = forms.TimeField(error_messages={"required": "Choose a time."})
    first_name = forms.CharField(max_length=80, widget=forms.TextInput(attrs={"autocomplete": "given-name"}))
    last_name = forms.CharField(max_length=80, widget=forms.TextInput(attrs={"autocomplete": "family-name"}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    phone = forms.CharField(
        max_length=30,
        validators=[phone_validator],
        widget=forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel"}),
    )
    date_of_birth = forms.DateField(required=False, widget=DateInput())
    notes = forms.CharField(
        required=False,
        max_length=1000,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Anything we should know? (optional)"}),
    )
    consent = forms.BooleanField(
        error_messages={"required": "Please confirm we may contact you about this booking."}
    )
    website = forms.CharField(required=False)  # honeypot: humans never see or fill it

    def clean_dentist(self):
        value = (self.cleaned_data.get("dentist") or "any").strip()
        if value in ("", "any"):
            return None
        try:
            return Dentist.objects.get(pk=int(value), is_active=True)
        except (ValueError, Dentist.DoesNotExist):
            raise forms.ValidationError("Choose a dentist from the list.") from None

    def clean_date_of_birth(self):
        dob = self.cleaned_data.get("date_of_birth")
        if dob and dob > timezone.localdate():
            raise forms.ValidationError("Date of birth cannot be in the future.")
        return dob

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean(self):
        data = super().clean()
        if data.get("website"):
            raise forms.ValidationError("We could not process this booking. Please call us instead.")
        service, day, at = data.get("service"), data.get("date"), data.get("time")
        if not (service and day and at) or "dentist" not in data:
            return data
        dentist = data.get("dentist")
        if dentist and not dentist.services.filter(pk=service.pk).exists():
            self.add_error("dentist", f"{dentist.full_name} does not offer {service.name}.")
            return data
        today = timezone.localdate()
        if day < today:
            self.add_error("date", "Choose a date from today onwards.")
            return data
        if day > today + timedelta(days=settings.ONLINE_BOOKING_HORIZON_DAYS):
            self.add_error("date", f"Online booking is open {settings.ONLINE_BOOKING_HORIZON_DAYS} days ahead.")
            return data
        slot = find_slot(service, day, at, dentist)
        if slot is None:
            self.add_error("time", "Sorry, that time is no longer available. Please pick another time.")
        else:
            data["slot_dentists"] = slot["dentists"]
        return data


def find_slot(service, day: date, at, dentist=None):
    key = at.strftime("%H:%M")
    slots = scheduling.available_slots(service, day, dentist, earliest=scheduling.online_earliest(day))
    return next((slot for slot in slots if slot["time"] == key), None)


class ManageBookingForm(forms.Form):
    reference = forms.CharField(
        max_length=12,
        label="Booking reference",
        widget=forms.TextInput(attrs={"placeholder": "IO-XXXXXX", "autocapitalize": "characters"}),
    )
    email = forms.EmailField(label="E-mail used for the booking")

    def clean_reference(self):
        value = self.cleaned_data["reference"].strip().upper().replace(" ", "")
        if not value.startswith("IO-"):
            value = "IO-" + value.removeprefix("IO")
        return value


def combine_local(day: date, at) -> datetime:
    return timezone.make_aware(datetime.combine(day, at))
