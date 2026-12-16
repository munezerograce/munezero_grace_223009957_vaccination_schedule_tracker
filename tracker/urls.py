from django.urls import path
from . import views

urlpatterns = [
    *[path(route, views.shell) for route in ("", "login", "register", "dashboard")],
    path("assets/<str:filename>", views.asset),
    path("_next/static/<path:filename>", views.next_asset),
    path("api/config", views.config),
    path("api/auth/<str:action>", views.auth),
    path("api/me", views.me),
    path("api/profiles", views.profiles),
    path("api/queue", views.queue),
    path("api/profiles/<int:child_id>", views.detail),
    path("api/profiles/<int:child_id>/doses/<int:dose_id>", views.administer),
    path("api/profiles/<int:child_id>/appointments", views.appointments),
    path("api/profiles/<int:child_id>/appointments/<int:appointment_id>", views.change_appointment),
    path("api/analytics/overdue", views.analytics),
    path("api/catalog", views.catalog),
    path("api/catalog/<int:schedule_id>", views.edit_schedule),
]
