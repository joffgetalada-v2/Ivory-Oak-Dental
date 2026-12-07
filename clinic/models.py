import secrets
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from .photos import CATEGORY_PHOTOS

WEEKDAY_CHOICES = [
    (0, "Monday"),
    (1, "Tuesday"),
    (2, "Wednesday"),
    (3, "Thursday"),
    (4, "Friday"),
    (5, "Saturday"),
    (6, "Sunday"),
]
WEEKDAY_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

REFERENCE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

phone_validator = RegexValidator(
    r"^[0-9+()\-.\s]{7,20}$",
    "Enter a valid phone number (digits, spaces and + ( ) - only).",
)


def generate_reference() -> str:
    """Short, human friendly booking code such as ``IO-7K3M9Q``."""
    return "IO-" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(6))


def initials_for(*names: str) -> str:
    return "".join(name[:1].upper() for name in names if name)[:2]


class Service(models.Model):
    class Category(models.TextChoices):
        PREVENTIVE = "preventive", "Preventive care"
        RESTORATIVE = "restorative", "Restorative"
        COSMETIC = "cosmetic", "Cosmetic"
        ORTHODONTICS = "orthodontics", "Orthodontics"
        SURGERY = "surgery", "Oral surgery"
        PEDIATRIC = "pediatric", "Kids' dentistry"
        EMERGENCY = "emergency", "Emergency"

    CATEGORY_ICONS = {
        "preventive": "shield-check",
        "restorative": "tooth",
        "cosmetic": "sparkles",
        "orthodontics": "smile",
        "surgery": "activity",
        "pediatric": "heart",
        "emergency": "zap",
    }

    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=110, unique=True, blank=True)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.PREVENTIVE)
    summary = models.CharField(max_length=180, help_text="One sentence shown on service cards.")
    description = models.TextField(blank=True)
    duration_minutes = models.PositiveSmallIntegerField(
        "Duration (minutes)",
        default=30,
        validators=[MinValueValidator(15), MaxValueValidator(240)],
        help_text="Use multiples of 15 minutes.",
    )
    price = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(0)]
    )
    price_from = models.BooleanField("Show as a starting price", default=False)
    is_active = models.BooleanField("Bookable", default=True)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "name"]

    def __str__(self) -> str:
        return self.name

    def clean(self):
        if self.duration_minutes and self.duration_minutes % settings.SLOT_STEP_MINUTES:
            raise ValidationError(
                {"duration_minutes": f"Use a multiple of {settings.SLOT_STEP_MINUTES} minutes."}
            )

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:100] or "service"
            slug, n = base, 2
            while Service.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def icon(self) -> str:
        return self.CATEGORY_ICONS.get(self.category, "tooth")

    @property
    def photo_key(self) -> str:
        """Key of the category's photo in ``clinic.photos.PHOTOS``."""
        return CATEGORY_PHOTOS.get(self.category, ("hero",))[0]


class Dentist(models.Model):
    first_name = models.CharField(max_length=60)
    last_name = models.CharField(max_length=60)
    credentials = models.CharField(max_length=40, blank=True, help_text="For example DDS, DMD or MS.")
    title = models.CharField("Role", max_length=80, help_text="For example General & Cosmetic Dentist.")
    bio = models.TextField(blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True, validators=[phone_validator])
    color = models.CharField(
        "Calendar color",
        max_length=7,
        default="#2F6F5E",
        validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", "Use a hex color such as #2F6F5E.")],
    )
    services = models.ManyToManyField(Service, related_name="dentists", blank=True)
    working_days = models.CharField(max_length=20, default="0,1,2,3,4")
    start_time = models.TimeField(default=time(9, 0))
    end_time = models.TimeField(default=time(17, 0))
    years_experience = models.PositiveSmallIntegerField(default=5)
    is_active = models.BooleanField("Accepting appointments", default=True)

    class Meta:
        ordering = ["last_name", "first_name"]

    def __str__(self) -> str:
        return self.full_name

    def clean(self):
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError({"end_time": "The working day must end after it starts."})

    @property
    def full_name(self) -> str:
        return f"Dr. {self.first_name} {self.last_name}"

    @property
    def initials(self) -> str:
        return initials_for(self.first_name, self.last_name)

    @property
    def working_days_list(self) -> list[int]:
        return sorted({int(d) for d in self.working_days.split(",") if d.strip().isdigit()})

    @property
    def working_days_display(self) -> str:
        days = self.working_days_list
        if not days:
            return "Not scheduled"
        if days == list(range(days[0], days[-1] + 1)) and len(days) > 2:
            return f"{WEEKDAY_SHORT[days[0]]} – {WEEKDAY_SHORT[days[-1]]}"
        return ", ".join(WEEKDAY_SHORT[d] for d in days)

    def works_on(self, day: date) -> bool:
        return day.weekday() in self.working_days_list


class Patient(models.Model):
    class Gender(models.TextChoices):
        FEMALE = "female", "Female"
        MALE = "male", "Male"
        NONBINARY = "nonbinary", "Non-binary"
        UNDISCLOSED = "undisclosed", "Prefer not to say"

    class Source(models.TextChoices):
        ONLINE = "online", "Online booking"
        PHONE = "phone", "Phone"
        WALK_IN = "walk_in", "Walk-in"
        REFERRAL = "referral", "Referral"

    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, validators=[phone_validator])
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=20, choices=Gender.choices, blank=True)
    address = models.CharField(max_length=255, blank=True)
    insurance_provider = models.CharField(max_length=120, blank=True)
    insurance_member_id = models.CharField("Insurance member ID", max_length=60, blank=True)
    allergies = models.CharField(max_length=200, blank=True, help_text="Shown as an alert on bookings.")
    medical_notes = models.TextField(blank=True)
    preferred_dentist = models.ForeignKey(
        Dentist, null=True, blank=True, on_delete=models.SET_NULL, related_name="preferred_by"
    )
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.PHONE)
    is_archived = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["last_name", "first_name"]
        indexes = [
            models.Index(fields=["last_name", "first_name"]),
            models.Index(fields=["email"]),
            models.Index(fields=["is_archived"]),
        ]

    def __str__(self) -> str:
        return self.full_name

    def get_absolute_url(self) -> str:
        return reverse("clinic:patient_detail", args=[self.pk])

    def clean(self):
        if self.date_of_birth and self.date_of_birth > timezone.localdate():
            raise ValidationError({"date_of_birth": "Date of birth cannot be in the future."})

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def initials(self) -> str:
        return initials_for(self.first_name, self.last_name)

    @property
    def code(self) -> str:
        return f"P-{self.pk:05d}" if self.pk else "New"

    @property
    def age(self) -> int | None:
        if not self.date_of_birth:
            return None
        today = timezone.localdate()
        dob = self.date_of_birth
        return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


class AppointmentQuerySet(models.QuerySet):
    def blocking(self):
        """Appointments that occupy the dentist's time."""
        return self.filter(status__in=Appointment.BLOCKING_STATUSES)

    def upcoming(self):
        now = timezone.localtime()
        return self.filter(
            models.Q(date__gt=now.date()) | models.Q(date=now.date(), end_time__gte=now.time())
        )

    def past(self):
        now = timezone.localtime()
        return self.filter(models.Q(date__lt=now.date()) | models.Q(date=now.date(), end_time__lt=now.time()))


class Appointment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        CHECKED_IN = "checked_in", "Checked in"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        NO_SHOW = "no_show", "No-show"

    class Channel(models.TextChoices):
        ONLINE = "online", "Online"
        PHONE = "phone", "Phone"
        WALK_IN = "walk_in", "Walk-in"
        FRONT_DESK = "front_desk", "Front desk"

    BLOCKING_STATUSES = (Status.PENDING, Status.CONFIRMED, Status.CHECKED_IN, Status.COMPLETED)
    OPEN_STATUSES = (Status.PENDING, Status.CONFIRMED)
    STATUS_TONES = {
        "pending": "amber",
        "confirmed": "teal",
        "checked_in": "violet",
        "completed": "green",
        "cancelled": "red",
        "no_show": "slate",
    }

    reference = models.CharField(max_length=12, unique=True, editable=False)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="appointments")
    dentist = models.ForeignKey(Dentist, on_delete=models.PROTECT, related_name="appointments")
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="appointments")
    date = models.DateField(db_index=True)
    start_time = models.TimeField()
    end_time = models.TimeField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CONFIRMED)
    channel = models.CharField(max_length=20, choices=Channel.choices, default=Channel.FRONT_DESK)
    price = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    reason = models.TextField("Notes from the patient", blank=True)
    internal_notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)
    status_changed_at = models.DateTimeField(null=True, blank=True)

    objects = AppointmentQuerySet.as_manager()

    class Meta:
        ordering = ["date", "start_time"]
        indexes = [
            models.Index(fields=["dentist", "date"]),
            models.Index(fields=["patient", "date"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self) -> str:
        return f"{self.reference} · {self.patient} · {self.date:%d %b %Y} {self.start_time:%H:%M}"

    def get_absolute_url(self) -> str:
        return reverse("clinic:appointment_detail", args=[self.pk])

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = generate_reference()
            while Appointment.objects.filter(reference=self.reference).exists():
                self.reference = generate_reference()
        if self.service_id and not self.end_time and self.start_time:
            self.end_time = (
                datetime.combine(date.min, self.start_time) + timedelta(minutes=self.service.duration_minutes)
            ).time()
        if self.price is None and self.service_id:
            self.price = self.service.price
        super().save(*args, **kwargs)

    # -- derived values -----------------------------------------------------
    @property
    def start_at(self) -> datetime:
        return timezone.make_aware(datetime.combine(self.date, self.start_time))

    @property
    def end_at(self) -> datetime:
        return timezone.make_aware(datetime.combine(self.date, self.end_time))

    @property
    def duration_minutes(self) -> int:
        start = self.start_time.hour * 60 + self.start_time.minute
        end = self.end_time.hour * 60 + self.end_time.minute
        return end - start

    @property
    def tone(self) -> str:
        return self.STATUS_TONES.get(self.status, "slate")

    @property
    def is_blocking(self) -> bool:
        return self.status in self.BLOCKING_STATUSES

    @property
    def is_past(self) -> bool:
        return self.end_at < timezone.now()

    @property
    def is_today(self) -> bool:
        return self.date == timezone.localdate()

    @property
    def can_cancel_online(self) -> bool:
        cutoff = timezone.now() + timedelta(hours=settings.ONLINE_CANCEL_CUTOFF_HOURS)
        return self.status in self.OPEN_STATUSES and self.start_at > cutoff

    def set_status(self, status: str) -> None:
        self.status = status
        self.status_changed_at = timezone.now()
