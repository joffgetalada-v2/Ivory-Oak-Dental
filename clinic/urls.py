from django.contrib.auth import views as auth_views
from django.urls import path

from .views import dashboard, public

app_name = "clinic"

urlpatterns = [
    # Public website
    path("", public.home, name="home"),
    path("services/", public.services, name="services"),
    path("team/", public.team, name="team"),
    path("credits/", public.credits, name="credits"),
    path("book/", public.book, name="book"),
    path("book/slots/", public.booking_slots, name="booking_slots"),
    path("book/confirmed/<str:reference>/", public.booking_confirmed, name="booking_confirmed"),
    path("book/<str:reference>/calendar.ics", public.booking_ics, name="booking_ics"),
    path("my-booking/", public.manage_booking, name="manage_booking"),
    path("my-booking/<str:reference>/", public.manage_booking_detail, name="manage_booking_detail"),
    # Accounts
    path(
        "accounts/login/",
        auth_views.LoginView.as_view(template_name="registration/login.html", redirect_authenticated_user=True),
        name="login",
    ),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/demo/", dashboard.demo_login, name="demo_login"),
    # Staff dashboard
    path("dashboard/", dashboard.home, name="dashboard"),
    path("dashboard/patients/", dashboard.PatientListView.as_view(), name="patient_list"),
    path("dashboard/patients/new/", dashboard.PatientCreateView.as_view(), name="patient_create"),
    path("dashboard/patients/export.csv", dashboard.patient_export, name="patient_export"),
    path("dashboard/patients/<int:pk>/", dashboard.PatientDetailView.as_view(), name="patient_detail"),
    path("dashboard/patients/<int:pk>/edit/", dashboard.PatientUpdateView.as_view(), name="patient_update"),
    path("dashboard/patients/<int:pk>/archive/", dashboard.patient_archive, name="patient_archive"),
    path("dashboard/patients/<int:pk>/delete/", dashboard.PatientDeleteView.as_view(), name="patient_delete"),
    path("dashboard/appointments/", dashboard.AppointmentListView.as_view(), name="appointment_list"),
    path("dashboard/appointments/new/", dashboard.AppointmentCreateView.as_view(), name="appointment_create"),
    path("dashboard/appointments/slots/", dashboard.staff_slots, name="staff_slots"),
    path("dashboard/appointments/<int:pk>/", dashboard.AppointmentDetailView.as_view(), name="appointment_detail"),
    path(
        "dashboard/appointments/<int:pk>/edit/", dashboard.AppointmentUpdateView.as_view(), name="appointment_update"
    ),
    path("dashboard/appointments/<int:pk>/status/", dashboard.appointment_status, name="appointment_status"),
    path(
        "dashboard/appointments/<int:pk>/delete/",
        dashboard.AppointmentDeleteView.as_view(),
        name="appointment_delete",
    ),
    path("dashboard/calendar/", dashboard.calendar, name="calendar"),
    path("dashboard/team/", dashboard.DentistListView.as_view(), name="dentist_list"),
    path("dashboard/team/new/", dashboard.DentistCreateView.as_view(), name="dentist_create"),
    path("dashboard/team/<int:pk>/edit/", dashboard.DentistUpdateView.as_view(), name="dentist_update"),
    path("dashboard/services/", dashboard.ServiceListView.as_view(), name="service_list"),
    path("dashboard/services/new/", dashboard.ServiceCreateView.as_view(), name="service_create"),
    path("dashboard/services/<int:pk>/edit/", dashboard.ServiceUpdateView.as_view(), name="service_update"),
    path("dashboard/demo/reset/", dashboard.demo_reset, name="demo_reset"),
    # Operations
    path("cron/refresh-demo/", dashboard.cron_refresh_demo, name="cron_refresh_demo"),
    path("healthz/", dashboard.healthz, name="healthz"),
]
