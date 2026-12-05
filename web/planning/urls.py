"""URLs de l'app planning (onglet « Planification », 6.41.0)."""

from django.urls import path

from . import views

urlpatterns = [
    path("etat/", views.EtatView.as_view(), name="planning-etat"),
    path("selection/", views.SelectionView.as_view(), name="planning-selection"),
    path("plan/", views.PlanView.as_view(), name="planning-plan"),
    path("save/", views.SaveView.as_view(), name="planning-save"),
]
