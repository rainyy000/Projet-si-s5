from django.urls import path 
from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('accommodation_units/', views.accommodation_list, name='accommodation_list'),
    path('accommodation_units/add/', views.add_accommodation_unit, name='add_accommodation_unit'),
    path('accommodation_units/<int:pk>/edit/', views.edit_accommodation_unit, name='edit_accommodation_unit'),
    path('accommodation_units/<int:pk>/delete/', views.delete_accommodation_unit, name='delete_accommodation_unit'),
]