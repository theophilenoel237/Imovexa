from django.urls import path
from . import views

app_name = 'dashboard'

urlpatterns = [
    path('', views.dashboard_home_view, name='home'),
    path('hod/', views.hod_dashboard_view, name='hod_dashboard'),
    path('coordinator/', views.coordinator_dashboard_view, name='coordinator_dashboard'),
]
