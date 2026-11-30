"""URLs de l'app cameras (v6.34)."""

from django.urls import path

from . import views

urlpatterns = [
    path("", views.cameras_view, name="cameras"),
    path("<str:cam_id>/snapshot.jpg", views.snapshot_view, name="camera-snapshot"),
]
