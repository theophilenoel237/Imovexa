import io
import os
import warnings
from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils.translation import gettext_lazy as _
from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PdfReadError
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
            'country': forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('e.g. Cameroon')}),
            'region_or_state': forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('e.g. Littoral, Centre')}),
            'city': forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('e.g. Douala, Yaoundé')}),
            'quarter_or_neighborhood': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': _('e.g. Chirak, Bonapriso, Akwa, Bastos')
            }),
            'nearby_landmark': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': _('e.g. Next to Total station, 50m from market junction')
            }),
            'street_address': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': _('Street name or door number (optional)')
            }),
            'latitude': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.000001',
                'placeholder': _('e.g. 4.051056')
            }),
            'longitude': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.000001',
                'placeholder': _('e.g. 9.767868')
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
            'title', 'title_fr', 'category', 'subcategory', 'listing_type',
            'price', 'currency', 'price_period', 'is_price_negotiable',
            'rental_deposit', 'rental_agency_fee', 'rental_service_charge', 'rental_utility_charge',
            'status', 'description', 'description_fr',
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
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('e.g. Modern 3-Bedroom Villa with Garden')}),
            'title_fr': forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('e.g. Villa Moderne de 3 Chambres avec Jardin (Optionnel)')}),
            'category': forms.Select(attrs={'class': 'form-select', 'id': 'id_category_select'}),
            'subcategory': forms.Select(attrs={'class': 'form-select', 'id': 'id_subcategory_select'}),
            'listing_type': forms.Select(attrs={'class': 'form-select'}),
            'price': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': _('e.g. 85000')}),
            'currency': forms.TextInput(attrs={'class': 'form-control', 'value': 'FCFA'}),
            'price_period': forms.Select(attrs={'class': 'form-select'}),
            'is_price_negotiable': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'rental_deposit': forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
            'rental_agency_fee': forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
            'rental_service_charge': forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
            'rental_utility_charge': forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': _('Detailed description of the property or vehicle, neighborhood amenities, accessibility...')}),
            'description_fr': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': _('Description détaillée en français (Optionnel)...')}),

            # Property specs
            'bedrooms': forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
            'bathrooms': forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
            'living_rooms': forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
            'kitchen_type': forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('e.g. Fitted American Kitchen')}),
            'surface_area_sqm': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': _('e.g. 150')}),
            'has_water_borehole': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'has_electricity_meter': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'has_parking': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_furnished': forms.CheckboxInput(attrs={'class': 'form-check-input'}),

            # Vehicle specs
            'vehicle_make': forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('e.g. Toyota, Mercedes, Hyundai')}),
            'vehicle_model': forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('e.g. RAV4, Land Cruiser, Elantra')}),
            'vehicle_year': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': _('e.g. 2021')}),
            'mileage_km': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': _('e.g. 45000')}),
            'transmission': forms.Select(attrs={'class': 'form-select'}),
            'fuel_type': forms.Select(attrs={'class': 'form-select'}),
            'vehicle_color': forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('e.g. Metallic Grey')}),

            # Land specs
            'land_size_sqm': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': _('e.g. 500')}),
            'has_land_title': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'zoning_type': forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('e.g. Residential, Commercial, Mixed')}),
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


RASTER_IMAGE_FORMATS = {
    'JPEG': 'jpg',
    'PNG': 'png',
    'WEBP': 'webp',
}
MAX_DOCUMENT_SIZE = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000


def _sanitize_raster_image(uploaded_file, max_size):
    if uploaded_file.size > max_size:
        raise ValidationError(_("The image must be no larger than %(size)s MB.") % {
            'size': max_size // (1024 * 1024),
        })

    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            uploaded_file.seek(0)
            with Image.open(uploaded_file) as image:
                image_format = image.format
                if image_format not in RASTER_IMAGE_FORMATS:
                    raise ValidationError(_("Upload a JPEG, PNG, or WebP image."))
                if image.width * image.height > MAX_IMAGE_PIXELS:
                    raise ValidationError(_("The image dimensions are too large."))
                image.verify()

            uploaded_file.seek(0)
            with Image.open(uploaded_file) as image:
                image.load()
                image = ImageOps.exif_transpose(image)
                if image_format == 'JPEG':
                    image = image.convert('RGB')
                elif image_format == 'PNG' and image.mode == 'P':
                    image = image.convert('RGBA' if 'transparency' in image.info else 'RGB')
                elif image_format == 'WEBP' and image.mode not in ('RGB', 'RGBA'):
                    image = image.convert('RGB')

                output = io.BytesIO()
                save_options = {'optimize': True}
                if image_format in ('JPEG', 'WEBP'):
                    save_options['quality'] = 90
                if image_format == 'WEBP':
                    save_options['method'] = 6
                image.save(output, format=image_format, **save_options)
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValidationError(_("The uploaded file is not a valid supported image.")) from exc

    if output.tell() > max_size:
        raise ValidationError(_("The processed image is too large."))

    name = os.path.splitext(os.path.basename(uploaded_file.name))[0] or 'image'
    clean_file = ContentFile(
        output.getvalue(),
        name=f"{name}.{RASTER_IMAGE_FORMATS[image_format]}",
    )
    return clean_file


def _validate_pdf(uploaded_file):
    try:
        uploaded_file.seek(0)
        reader = PdfReader(uploaded_file, strict=True)
        if reader.is_encrypted or not reader.pages:
            raise ValidationError(_("Upload a readable PDF document with at least one page."))
    except ValidationError:
        raise
    except (PdfReadError, ValueError, OSError, EOFError) as exc:
        raise ValidationError(_("The uploaded document is not a valid PDF file.")) from exc
    finally:
        uploaded_file.seek(0)
    return uploaded_file


class ListingPhotosUploadForm(forms.Form):
    """Form supporting batch image uploads for a listing."""
    photos = MultipleFileField(
        label=_("Upload Photographs"),
        required=False,
        widget=MultipleFileInput(attrs={
            'class': 'form-control',
            'accept': '.jpg,.jpeg,.png,.webp',
        }),
    )

    def clean_photos(self):
        files = [file for file in (self.cleaned_data.get('photos') or []) if file]
        return [_sanitize_raster_image(file, settings.MAX_UPLOAD_SIZE) for file in files]


class ListingDocumentsUploadForm(forms.Form):
    documents = MultipleFileField(
        label=_("Supporting Ownership Documents"),
        required=False,
        widget=MultipleFileInput(attrs={
            'class': 'form-control',
            'accept': '.pdf,.jpg,.jpeg,.png',
        }),
    )

    def clean_documents(self):
        files = [file for file in (self.cleaned_data.get('documents') or []) if file]
        cleaned_files = []
        for file in files:
            extension = os.path.splitext(file.name)[1].lower()
            if extension not in {'.pdf', '.jpg', '.jpeg', '.png'}:
                raise forms.ValidationError(_("Supporting documents must be PDF, JPG, or PNG files."))
            if file.size > MAX_DOCUMENT_SIZE:
                raise forms.ValidationError(_("Each supporting document must be no larger than 10 MB."))
            if extension == '.pdf':
                cleaned_files.append(_validate_pdf(file))
            else:
                cleaned_files.append(_sanitize_raster_image(file, MAX_DOCUMENT_SIZE))
        return cleaned_files


class CategoryForm(forms.ModelForm):
    """HOD category management form."""
    class Meta:
        model = Category
        fields = ['name', 'category_type', 'description', 'icon', 'sort_order', 'is_active']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'category_type': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'icon': forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('e.g. bi-house-door, bi-car-front')}),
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
