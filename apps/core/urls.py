from django.urls import path
from . import views

app_name = 'core'

urlpatterns = [
    path('about/', views.about_view, name='about'),
    path('faq/', views.faq_view, name='faq'),
    path('contact/', views.contact_view, name='contact'),
    path('terms/', views.terms_view, name='terms'),
    path('support-requests/<int:request_id>/', views.support_request_detail_view, name='support_request_detail'),
    path('hod/audit-logs/', views.audit_logs_view, name='audit_logs'),
    path('set-language/<str:lang_code>/', views.set_language_view, name='set_language'),
]
