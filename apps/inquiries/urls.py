from django.urls import path
from . import views

app_name = 'inquiries'

urlpatterns = [
    # HOD central inbox
    path('hod/inbox/', views.hod_central_inbox_view, name='hod_inbox'),
    # Coordinator & Staff inbox
    path('workspace/inbox/', views.coordinator_inbox_view, name='coordinator_inbox'),
    # Detailed inquiry thread & appointment management
    path('thread/<int:inquiry_id>/', views.inquiry_thread_view, name='inquiry_thread'),
    path('rating/<uuid:token>/', views.customer_rating_view, name='customer_rating'),
]
