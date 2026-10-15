from django.urls import path
from . import views

app_name = 'accounts'

urlpatterns = [
    path('register/', views.register_coordinator_view, name='register'),
    path('approval-pending/', views.approval_pending_view, name='approval_pending'),
    path('inactive/', views.account_inactive_view, name='account_inactive'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('profile/', views.profile_view, name='profile'),

    # HOD Coordinator Administration
    path('hod/coordinators/', views.hod_coordinators_list_view, name='hod_coordinators_list'),
    path('hod/coordinators/<int:user_id>/', views.hod_coordinator_detail_view, name='hod_coordinator_detail'),
]
