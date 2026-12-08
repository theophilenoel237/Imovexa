from django.urls import path
from . import views

app_name = 'accounts'

urlpatterns = [
    path('register/', views.register_coordinator_view, name='register'),
    path('approval-pending/', views.approval_pending_view, name='approval_pending'),
    path('inactive/', views.account_inactive_view, name='account_inactive'),
    path('google/not-configured/', views.google_auth_not_configured_view, name='google_not_configured'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('profile/', views.profile_view, name='profile'),
    path('subscriptions/', views.subscriptions_view, name='subscriptions'),
    path('communication/', views.coordinator_communication_view, name='my_communication'),
    path('communication/<int:user_id>/', views.coordinator_communication_view, name='coordinator_communication'),

    # HOD Coordinator Administration
    path('hod/coordinators/', views.hod_coordinators_list_view, name='hod_coordinators_list'),
    path('hod/coordinators/<int:user_id>/', views.hod_coordinator_detail_view, name='hod_coordinator_detail'),
    path('hod/accounts/', views.hod_accounts_list_view, name='hod_accounts_list'),
    path('hod/accounts/<int:user_id>/', views.hod_coordinator_detail_view, name='hod_account_detail'),
    path('hod/communications/', views.hod_communications_list_view, name='hod_communications_list'),
    path('hod/subscriptions/', views.hod_subscriptions_view, name='hod_subscriptions'),
]
