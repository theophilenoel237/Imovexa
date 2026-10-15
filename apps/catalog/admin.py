from django.contrib import admin
from .models import Category, SubCategory, Location, Listing, ListingImage


class ListingImageInline(admin.TabularInline):
    model = ListingImage
    extra = 1


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'category_type', 'slug', 'is_active', 'sort_order')
    list_filter = ('category_type', 'is_active')
    search_fields = ('name', 'slug')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(SubCategory)
class SubCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'slug', 'is_active', 'sort_order')
    list_filter = ('category', 'is_active')
    search_fields = ('name', 'slug')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ('quarter_or_neighborhood', 'city', 'country', 'nearby_landmark', 'latitude', 'longitude')
    search_fields = ('quarter_or_neighborhood', 'city', 'nearby_landmark', 'street_address')
    list_filter = ('city', 'country')


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ('reference_code', 'title', 'coordinator', 'category', 'subcategory', 'price', 'listing_type', 'status', 'is_featured', 'created_at')
    list_filter = ('status', 'listing_type', 'is_featured', 'category', 'location__city')
    search_fields = ('title', 'reference_code', 'description', 'location__quarter_or_neighborhood')
    inlines = [ListingImageInline]
    readonly_fields = ('reference_code', 'views_count', 'created_at', 'updated_at', 'published_at')


@admin.register(ListingImage)
class ListingImageAdmin(admin.ModelAdmin):
    list_display = ('listing', 'caption', 'is_primary', 'sort_order', 'created_at')
    list_filter = ('is_primary',)
