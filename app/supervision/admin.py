from django.contrib import admin

from .models import SupervisionAppointment, SupervisionDay, SupervisionPreference, SupervisionRound


@admin.register(SupervisionRound)
class SupervisionRoundAdmin(admin.ModelAdmin):
    list_display = ("name", "academic_year", "is_open", "created_at")
    filter_horizontal = ("online_only_companies",)


@admin.register(SupervisionDay)
class SupervisionDayAdmin(admin.ModelAdmin):
    list_display = ("date", "round", "onsite_capacity", "note")
    list_filter = ("round",)


@admin.register(SupervisionPreference)
class SupervisionPreferenceAdmin(admin.ModelAdmin):
    list_display = ("job_application", "round", "preferred_mode", "updated_at")
    list_filter = ("round", "preferred_mode")


@admin.register(SupervisionAppointment)
class SupervisionAppointmentAdmin(admin.ModelAdmin):
    list_display = ("job_application", "day", "time", "mode", "status", "notified_at")
    list_filter = ("status", "mode", "day__round")
