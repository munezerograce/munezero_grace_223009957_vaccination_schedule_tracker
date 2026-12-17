from django.urls import path, register_converter
from . import views
from .database import RecordId

register_converter(RecordId, "record_id")

urlpatterns = [
    *[path(route, views.shell) for route in ("", "login", "register", "dashboard", "forgot-password", "reset-password")],
    path("assets/<str:filename>", views.asset),
    path("api/config", views.config),
    path("api/auth/<str:action>", views.auth),
    path("api/me", views.me),
    path("api/providers", views.provider_access),
    path("api/profiles", views.profiles),
    path("api/queue", views.queue),
    path("api/profiles/<record_id:child_id>", views.detail),
    path("api/guardian-shares", views.guardian_shares),
    path("api/profiles/<record_id:child_id>/guardian-shares", views.guardian_shares),
    path("api/profiles/<record_id:child_id>/doses/<record_id:dose_id>", views.administer),
    path("api/profiles/<record_id:child_id>/appointments", views.appointments),
    path("api/profiles/<record_id:child_id>/appointments/<record_id:appointment_id>", views.change_appointment),
    path("api/profiles/<record_id:child_id>/appointments/<record_id:appointment_id>/remind", views.remind),
    path("api/analytics/overdue", views.analytics),
    path("api/catalog", views.catalog),
    path("api/catalog/<record_id:schedule_id>", views.edit_schedule),
]
