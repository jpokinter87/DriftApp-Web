"""
URL configuration for DriftApp Web.
"""

from django.contrib import admin
from django.http import HttpResponse
from django.urls import path, include
from django.views.generic import TemplateView

urlpatterns = [
    path("admin/", admin.site.urls),
    # API REST
    path("api/tracking/", include("tracking.urls")),
    path("api/hardware/", include("hardware.urls")),
    path("api/health/", include("health.urls")),
    path("api/session/", include("session.urls")),
    path("api/cimier/", include("cimier.urls")),
    path("api/configuration/", include("configuration.urls")),
    path("api/cameras/", include("cameras.urls")),
    path("api/planning/", include("planning.urls")),
    # Interface web principale
    path(
        "",
        TemplateView.as_view(
            template_name="dashboard.html", extra_context={"active_tab": "control"}
        ),
        name="dashboard",
    ),
    path(
        "session/",
        TemplateView.as_view(template_name="session.html", extra_context={"active_tab": "session"}),
        name="session",
    ),
    path(
        "planification/",
        TemplateView.as_view(
            template_name="planning.html", extra_context={"active_tab": "planning"}
        ),
        name="planning",
    ),
    path(
        "configuration/",
        TemplateView.as_view(
            template_name="configuration.html", extra_context={"active_tab": "config"}
        ),
        name="configuration",
    ),
    # Favicon (évite les 404 dans les logs)
    path("favicon.ico", lambda r: HttpResponse(status=204)),
]
