from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0003_listing_sale_review_status_listingdocument'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='listing',
            name='verification_status',
            field=models.CharField(
                choices=[
                    ('UNVERIFIED', 'Not Verified'),
                    ('PENDING', 'Verification Pending'),
                    ('VERIFIED', 'Verified'),
                    ('REJECTED', 'Verification Rejected'),
                ],
                db_index=True,
                default='UNVERIFIED',
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name='listing',
            name='verified_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='listing',
            name='verified_by',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='verified_listings',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name='listing',
            name='availability_confirmed_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='listing',
            name='availability_confirmed_by',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='availability_confirmed_listings',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name='listing',
            name='rental_deposit',
            field=models.DecimalField(
                blank=True, decimal_places=0, max_digits=12,
                null=True, verbose_name='Security / Advance Deposit',
            ),
        ),
        migrations.AddField(
            model_name='listing',
            name='rental_agency_fee',
            field=models.DecimalField(
                blank=True, decimal_places=0, max_digits=12,
                null=True, verbose_name='Agency Fee',
            ),
        ),
        migrations.AddField(
            model_name='listing',
            name='rental_service_charge',
            field=models.DecimalField(
                blank=True, decimal_places=0, max_digits=12,
                null=True, verbose_name='Monthly Service Charge',
            ),
        ),
        migrations.AddField(
            model_name='listing',
            name='rental_utility_charge',
            field=models.DecimalField(
                blank=True, decimal_places=0, max_digits=12,
                null=True, verbose_name='Estimated Monthly Utilities',
            ),
        ),
    ]
