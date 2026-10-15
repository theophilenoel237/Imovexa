from django import forms
from .models import Listing, Location, ListingImage, Category, SubCategory


class LocationForm(forms.ModelForm):
    """Form for geographical location attributes."""
    class Meta:
        model = Location
        fields = [
            'country', 'region_or_state', 'city',
            'quarter_or_neighborhood', 'nearby_landmark',
            'street_address', 'latitude', 'longitude',
            'is_exact_address_hidden'
        ]
        widgets = {
            'country': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Cameroon'}),
            'region_or_state': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Littoral, Centre'}),
            'city': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Douala, Yaoundé'}),
            'quarter_or_neighborhood': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Chirak, Bonapriso, Akwa, Bastos'
            }),
            'nearby_landmark': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Next to Total station, 50m from market junction'
            }),
            'street_address': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Street name or door number (optional)'
            }),
            'latitude': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.000001',
                'placeholder': 'e.g. 4.051056'
            }),
            'longitude': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.000001',
                'placeholder': 'e.g. 9.767868'
            }),
            'is_exact_address_hidden': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class ListingForm(forms.ModelForm):
    """
    Coordinator and HOD form for creating and updating listings.
    Supports houses, apartments, vehicles, and land with specialized fieldsets.
    """
    class Meta:
        model = Listing
        fields = [
            'title', 'category', 'subcategory', 'listing_type',
            'price', 'currency', 'price_period', 'is_price_negotiable',
            'status', 'description',
            # Property specs
            'bedrooms', 'bathrooms', 'living_rooms', 'kitchen_type',
            'surface_area_sqm', 'has_water_borehole', 'has_electricity_meter',
            'has_parking', 'is_furnished',
            # Vehicle specs
            'vehicle_make', 'vehicle_model', 'vehicle_year',
            'mileage_km', 'transmission', 'fuel_type', 'vehicle_color',
            # Land specs
            'land_size_sqm', 'has_land_title', 'zoning_type'
        ]
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Modern 3-Bedroom Villa with Garden'}),
            'category': forms.Select(attrs={'class': 'form-select', 'id': 'id_category_select'}),
            'subcategory': forms.Select(attrs={'class': 'form-select', 'id': 'id_subcategory_select'}),
            'listing_type': forms.Select(attrs={'class': 'form-select'}),
            'price': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'e.g. 85000'}),
            'currency': forms.TextInput(attrs={'class': 'form-control', 'value': 'FCFA'}),
            'price_period': forms.Select(attrs={'class': 'form-select'}),
            'is_price_negotiable': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 5, 'placeholder': 'Detailed description of the property or vehicle, neighborhood amenities, accessibility...'}),

            # Property specs
            'bedrooms': forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
            'bathrooms': forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
            'living_rooms': forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
            'kitchen_type': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Fitted American Kitchen'}),
            'surface_area_sqm': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'e.g. 150'}),
            'has_water_borehole': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'has_electricity_meter': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'has_parking': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_furnished': forms.CheckboxInput(attrs={'class': 'form-check-input'}),

            # Vehicle specs
            'vehicle_make': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Toyota, Mercedes, Hyundai'}),
            'vehicle_model': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. RAV4, Land Cruiser, Elantra'}),
            'vehicle_year': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'e.g. 2021'}),
            'mileage_km': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'e.g. 45000'}),
            'transmission': forms.Select(attrs={'class': 'form-select'}),
            'fuel_type': forms.Select(attrs={'class': 'form-select'}),
            'vehicle_color': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Metallic Grey'}),

            # Land specs
            'land_size_sqm': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'e.g. 500'}),
            'has_land_title': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'zoning_type': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Residential, Commercial, Mixed'}),
        }


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_file_clean = super().clean
        if isinstance(data, (list, tuple)):
            result = [single_file_clean(d, initial) for d in data]
        else:
            result = single_file_clean(data, initial)
        return result


class ListingPhotosUploadForm(forms.Form):
    """Form supporting batch image uploads for a listing."""
    photos = MultipleFileField(label="Upload Photographs", required=False)


class CategoryForm(forms.ModelForm):
    """HOD category management form."""
    class Meta:
        model = Category
        fields = ['name', 'category_type', 'description', 'icon', 'sort_order', 'is_active']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'category_type': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'icon': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. bi-house-door, bi-car-front'}),
            'sort_order': forms.NumberInput(attrs={'class': 'form-control'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class SubCategoryForm(forms.ModelForm):
    """HOD subcategory management form."""
    class Meta:
        model = SubCategory
        fields = ['category', 'name', 'description', 'sort_order', 'is_active']
        widgets = {
            'category': forms.Select(attrs={'class': 'form-select'}),
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'sort_order': forms.NumberInput(attrs={'class': 'form-control'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
