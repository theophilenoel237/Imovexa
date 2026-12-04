from django.urls import path
from . import views_public, views_coordinator, views_hod

app_name = 'catalog'

urlpatterns = [
    # Public views
    path('', views_public.home_view, name='home'),
    path('robots.txt', views_public.robots_txt_view, name='robots'),
    path('sitemap.xml', views_public.sitemap_xml_view, name='sitemap'),
    path('static/manifest.json', views_public.manifest_view, name='manifest'),
    path('static/service-worker.js', views_public.service_worker_view, name='service_worker'),
    path('static/img/imovexa-icon.svg', views_public.pwa_icon_view, name='pwa_icon'),
    path('search/', views_public.search_view, name='search'),
    path('listing/<slug:slug>/', views_public.listing_detail_view, name='listing_detail'),
    path('favorites/', views_public.favorites_view, name='favorites'),
    path('favorites/<int:listing_id>/toggle/', views_public.favorite_toggle_view, name='favorite_toggle'),
    path('saved-searches/', views_public.saved_searches_view, name='saved_searches'),
    path('saved-searches/create/', views_public.saved_search_create_view, name='saved_search_create'),
    path('compare/', views_public.comparison_view, name='comparison'),
    path('compare/<int:listing_id>/toggle/', views_public.comparison_toggle_view, name='comparison_toggle'),

    # Coordinator listing management
    path('coordinator/listings/', views_coordinator.coordinator_listings_list_view, name='coordinator_listings'),
    path('coordinator/listings/create/', views_coordinator.coordinator_listing_create_view, name='coordinator_listing_create'),
    path('coordinator/listings/<int:listing_id>/edit/', views_coordinator.coordinator_listing_edit_view, name='coordinator_listing_edit'),
    path('coordinator/listings/<int:listing_id>/status/', views_coordinator.coordinator_listing_status_update_view, name='coordinator_listing_status'),
    path('coordinator/listings/<int:listing_id>/delete/', views_coordinator.coordinator_listing_delete_view, name='coordinator_listing_delete'),
    path('coordinator/images/<int:image_id>/delete/', views_coordinator.coordinator_image_delete_view, name='coordinator_image_delete'),

    # HOD listing oversight and categories
    path('hod/listings/', views_hod.hod_all_listings_view, name='hod_all_listings'),
    path('hod/listings/<int:listing_id>/feature/', views_hod.hod_listing_toggle_featured_view, name='hod_listing_feature_toggle'),
    path('hod/listings/<int:listing_id>/verification/', views_hod.hod_listing_verification_view, name='hod_listing_verification'),
    path('hod/listings/<int:listing_id>/review/', views_hod.hod_listing_review_view, name='hod_listing_review'),
    path('hod/documents/<int:document_id>/', views_hod.hod_listing_document_view, name='hod_listing_document'),
    path('hod/categories/', views_hod.hod_categories_list_view, name='hod_categories'),
    path('hod/categories/<int:category_id>/edit/', views_hod.hod_category_edit_view, name='hod_category_edit'),
]
