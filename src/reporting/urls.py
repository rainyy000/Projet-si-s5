from django.urls import path

from . import views

app_name = "reporting"
urlpatterns = [
    path("occupancy/", views.occupancy_view, name="occupancy"),
    path("applications/", views.applications_view, name="applications"),
]
