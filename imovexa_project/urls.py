"""
URL configuration for Imovexa project.
"""

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic import RedirectView

urlpatterns = [
    # Django Built-in Admin
    path('admin/', admin.site.urls),
    path(
        'auth/login/',
        RedirectView.as_view(pattern_name='accounts:login'),
        name='account_login',
    ),
    path('auth/', include('allauth.socialaccount.urls')),
    path('auth/', include('allauth.socialaccount.providers.google.urls')),

    # Imovexa modular apps
    path('', include('apps.catalog.urls')),
    path('accounts/', include('apps.accounts.urls')),
    path('inquiries/', include('apps.inquiries.urls')),
    path('dashboard/', include('apps.dashboard.urls')),
    path('info/', include('apps.core.urls')),

    # Internationalization language switcher
    path('i18n/', include('django.conf.urls.i18n')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
