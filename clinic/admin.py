from django.contrib import admin

from .models import Appointment, Dentist, Patient, Service

admin.site.site_header = "Ivory & Oak Dental · Admin"
admin.site.site_title = "Ivory & Oak admin"
admin.site.index_title = "Clinic data"


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "duration_minutes", "price", "is_active", "display_order")
    list_filter = ("category", "is_active")
    list_editable = ("is_active", "display_order")
    search_fields = ("name", "summary")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Dentist)
class DentistAdmin(admin.ModelAdmin):
    list_display = ("full_name", "title", "working_days_display", "start_time", "end_time", "is_active")
    list_filter = ("is_active",)
    search_fields = ("first_name", "last_name", "title")
    filter_horizontal = ("services",)


class AppointmentInline(admin.TabularInline):
    model = Appointment
    extra = 0
    fields = ("reference", "date", "start_time", "service", "dentist", "status")
    readonly_fields = ("reference",)
    show_change_link = True


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ("full_name", "code", "email", "phone", "preferred_dentist", "is_archived", "created_at")
    list_filter = ("is_archived", "source", "preferred_dentist")
    search_fields = ("first_name", "last_name", "email", "phone")
    inlines = [AppointmentInline]


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("reference", "date", "start_time", "patient", "service", "dentist", "status", "channel")
    list_filter = ("status", "channel", "dentist", "date")
    search_fields = ("reference", "patient__first_name", "patient__last_name", "patient__email")
    date_hierarchy = "date"
    autocomplete_fields = ("patient",)
    readonly_fields = ("reference", "created_at", "updated_at")
