import datetime
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.accounts.models import CustomUser
from apps.catalog.models import Category, SubCategory, Location, Listing
from django.core import mail
from apps.inquiries.models import Inquiry, InquiryMessage, Appointment, CustomerRating
from apps.inquiries.forms import AppointmentUpdateForm, InquiryAssignmentForm


class InquiriesAndAppointmentsWorkflowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()

        self.hod = CustomUser.objects.create_superuser(
            email='hod.inq@imovexa.cm',
            password='TestPassword123!',
            full_name='Dr. HOD Inquiry'
        )
        self.coord = CustomUser.objects.create_user(
            email='coord.staff@imovexa.cm',
            password='TestPassword123!',
            full_name='Marcelle Staff',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.ACTIVE,
            is_approved=True
        )

        cat = Category.objects.create(name='Properties', slug='properties')
        sub = SubCategory.objects.create(category=cat, name='House', slug='house')
        loc = Location.objects.create(quarter_or_neighborhood='Chirak', city='Douala')
        self.listing = Listing.objects.create(
            reference_code='IMX-INQ-001',
            title='House for Rent in Chirak',
            coordinator=self.coord,
            category=cat,
            subcategory=sub,
            location=loc,
            price=85000,
            status=Listing.Status.AVAILABLE,
            description='House in Chirak'
        )

    def test_public_visitor_can_submit_inquiry(self):
        """Anonymous visitor can submit an inquiry without creating an account."""
        response = self.client.post(
            reverse('catalog:listing_detail', kwargs={'slug': self.listing.slug}),
            {
                'customer_name': 'Marie Dupont',
                'customer_phone': '+237 670 12 34 56',
                'customer_email': 'marie@example.com',
                'preferred_channel': 'WHATSAPP',
                'message': 'Good afternoon. I am interested in this house in Chirak. Is it still available?',
            }
        )
        self.assertEqual(response.status_code, 302)
        inquiry = Inquiry.objects.get(customer_name='Marie Dupont')
        self.assertEqual(inquiry.listing, self.listing)
        self.assertEqual(inquiry.status, Inquiry.Status.NEW)
        self.assertTrue(inquiry.reference_number.startswith('INQ-'))

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
        IMOVEXA_SUPPORT_EMAIL='support@example.com',
    )
    def test_public_inquiry_notifies_support_and_acknowledges_customer(self):
        response = self.client.post(
            reverse('catalog:listing_detail', kwargs={'slug': self.listing.slug}),
            {
                'customer_name': 'Email Client',
                'customer_phone': '+237 670 00 00 09',
                'customer_email': 'client@example.com',
                'preferred_channel': 'EMAIL',
                'message': 'Please send me more information about this listing.',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[0].to, ['support@example.com'])
        self.assertEqual(mail.outbox[1].to, ['client@example.com'])
        self.assertEqual(mail.outbox[0].reply_to, ['client@example.com'])
        self.assertEqual(mail.outbox[1].reply_to, ['support@example.com'])
        inquiry = Inquiry.objects.get(customer_email='client@example.com')
        self.assertIn(inquiry.reference_number, mail.outbox[0].body)
        self.assertIn(inquiry.reference_number, mail.outbox[1].subject)

    def test_public_visitor_can_request_visit_appointment(self):
        """Visitor checking the visit box creates both Inquiry and Appointment."""
        visit_date = datetime.date.today() + datetime.timedelta(days=3)
        response = self.client.post(
            reverse('catalog:listing_detail', kwargs={'slug': self.listing.slug}),
            {
                'customer_name': 'Jean Paul',
                'customer_phone': '+237 690 98 76 54',
                'preferred_channel': 'CALL',
                'message': 'I want to visit this property.',
                'request_visit': True,
                'visit_date': visit_date.strftime('%Y-%m-%d'),
                'visit_time_slot': 'Morning (08:30 - 11:30)',
            }
        )
        self.assertEqual(response.status_code, 302)
        inquiry = Inquiry.objects.get(customer_name='Jean Paul')
        self.assertTrue(hasattr(inquiry, 'appointment'))
        self.assertEqual(inquiry.appointment.requested_date, visit_date)
        self.assertEqual(inquiry.appointment.status, Appointment.Status.REQUESTED)

    def test_public_visit_request_rejects_past_date(self):
        response = self.client.post(
            reverse('catalog:listing_detail', kwargs={'slug': self.listing.slug}),
            {
                'customer_name': 'Past Date Client',
                'customer_phone': '+237 690 98 76 50',
                'preferred_channel': 'CALL',
                'message': 'I want to visit this property.',
                'request_visit': True,
                'visit_date': (datetime.date.today() - datetime.timedelta(days=1)).strftime('%Y-%m-%d'),
                'visit_time_slot': 'Morning (08:30 - 11:30)',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Inquiry.objects.count(), 0)
        self.assertContains(response, 'The requested visit date cannot be in the past.')

    def test_appointment_confirmation_requires_a_future_datetime(self):
        inquiry = Inquiry.objects.create(
            listing=self.listing,
            customer_name='Appointment Client',
            customer_phone='+237 600 00 00 02',
            message='Please arrange a visit.',
        )
        appointment = Appointment.objects.create(
            inquiry=inquiry,
            listing=self.listing,
            requested_date=timezone.localdate() + datetime.timedelta(days=2),
            requested_time='Morning (08:30 - 11:30)',
        )
        form = AppointmentUpdateForm(
            data={
                'status': Appointment.Status.CONFIRMED,
                'confirmed_date_time': '2020-01-01T10:00',
                'staff_notes': '',
            },
            instance=appointment,
        )
        self.assertFalse(form.is_valid())
        self.assertIn('confirmed_date_time', form.errors)

        self.client.force_login(self.hod)
        response = self.client.post(
            reverse('inquiries:inquiry_thread', kwargs={'inquiry_id': inquiry.id}),
            {
                'update_appointment': '1',
                'status': Appointment.Status.CONFIRMED,
                'confirmed_date_time': '2020-01-01T10:00',
                'staff_notes': '',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The confirmed visit must be in the future.')

        future_time = timezone.localtime(timezone.now() + datetime.timedelta(days=2))
        form = AppointmentUpdateForm(
            data={
                'status': Appointment.Status.CONFIRMED,
                'confirmed_date_time': future_time.strftime('%Y-%m-%dT%H:%M'),
                'staff_notes': '',
            },
            instance=appointment,
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_appointment_listing_must_match_its_inquiry(self):
        inquiry = Inquiry.objects.create(
            listing=self.listing,
            customer_name='Listing Match Client',
            customer_phone='+237 600 00 00 04',
            message='Please arrange a visit.',
        )
        other_location = Location.objects.create(
            quarter_or_neighborhood='Bonapriso',
            city='Douala',
        )
        other_listing = Listing.objects.create(
            reference_code='IMX-INQ-OTHER',
            title='Different Listing',
            coordinator=self.coord,
            category=self.listing.category,
            subcategory=self.listing.subcategory,
            location=other_location,
            price=50000,
            description='Another listing.',
        )
        appointment = Appointment(
            inquiry=inquiry,
            listing=other_listing,
            requested_date=timezone.localdate() + datetime.timedelta(days=2),
            requested_time='Morning (08:30 - 11:30)',
        )

        with self.assertRaises(ValidationError) as error:
            appointment.full_clean()

        self.assertIn('__all__', error.exception.message_dict)

        with self.assertRaises(ValidationError):
            appointment.save()

    def test_appointment_cannot_omit_inquiry_listing(self):
        inquiry = Inquiry.objects.create(
            listing=self.listing,
            customer_name='Missing Listing Client',
            customer_phone='+237 600 00 00 05',
            message='Please arrange a visit.',
        )
        appointment = Appointment(
            inquiry=inquiry,
            requested_date=timezone.localdate() + datetime.timedelta(days=2),
            requested_time='Morning (08:30 - 11:30)',
        )

        with self.assertRaises(ValidationError) as error:
            appointment.save()

        self.assertIn('__all__', error.exception.message_dict)
        self.assertFalse(Appointment.objects.filter(inquiry=inquiry).exists())

    def test_appointment_without_listing_is_allowed_for_unlinked_inquiry(self):
        inquiry = Inquiry.objects.create(
            customer_name='General Inquiry Client',
            customer_phone='+237 600 00 00 06',
            message='I would like general assistance.',
        )
        appointment = Appointment.objects.create(
            inquiry=inquiry,
            requested_date=timezone.localdate() + datetime.timedelta(days=2),
            requested_time='Afternoon (14:00 - 17:00)',
        )

        self.assertIsNone(appointment.listing_id)
        self.assertEqual(appointment.listing_reference, '')
        self.assertEqual(appointment.listing_title, '')

    def test_honeypot_submission_is_rejected(self):
        response = self.client.post(
            reverse('catalog:listing_detail', kwargs={'slug': self.listing.slug}),
            {
                'customer_name': 'Automated sender',
                'customer_phone': '+237 670 00 00 01',
                'customer_email': '',
                'preferred_channel': 'WHATSAPP',
                'message': 'This should not be saved.',
                'website': 'https://spam.example',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Inquiry.objects.count(), 0)
        self.assertContains(response, 'This inquiry could not be accepted.')

    def test_public_inquiries_are_limited_to_five_per_ip_in_ten_minutes(self):
        url = reverse('catalog:listing_detail', kwargs={'slug': self.listing.slug})
        for attempt in range(5):
            response = self.client.post(
                url,
                {
                    'customer_name': f'Client {attempt}',
                    'customer_phone': f'+237 670 00 00 0{attempt}',
                    'customer_email': '',
                    'preferred_channel': 'WHATSAPP',
                    'message': 'I am interested in this listing.',
                },
                REMOTE_ADDR='192.0.2.21',
            )
            self.assertEqual(response.status_code, 302)

        response = self.client.post(
            url,
            {
                'customer_name': 'Client over limit',
                'customer_phone': '+237 670 00 00 09',
                'preferred_channel': 'WHATSAPP',
                'message': 'I am interested in this listing.',
            },
            REMOTE_ADDR='192.0.2.21',
        )
        self.assertEqual(response.status_code, 429)
        self.assertEqual(Inquiry.objects.count(), 5)

    def test_coordinator_inbox_visibility_matches_thread_access_policy(self):
        assigned = Inquiry.objects.create(
            listing=self.listing,
            assigned_to=self.coord,
            customer_name='Assigned Client',
            customer_phone='+237 600 00 00 10',
            message='Assigned inquiry',
        )
        owned_only = Inquiry.objects.create(
            listing=self.listing,
            customer_name='Owned Listing Client',
            customer_phone='+237 600 00 00 11',
            message='Owned listing inquiry',
        )
        both = Inquiry.objects.create(
            listing=self.listing,
            assigned_to=self.coord,
            customer_name='Both Conditions Client',
            customer_phone='+237 600 00 00 12',
            message='Assigned and owned inquiry',
        )

        other_coord = CustomUser.objects.create_user(
            email='other.inbox@imovexa.cm',
            password='TestPassword123!',
            full_name='Other Inbox Coordinator',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.ACTIVE,
            is_approved=True,
        )
        other_location = Location.objects.create(quarter_or_neighborhood='Akwa', city='Douala')
        other_listing = Listing.objects.create(
            reference_code='IMX-INQ-OTHER-INBOX',
            title='Other Coordinator Listing',
            coordinator=other_coord,
            category=self.listing.category,
            subcategory=self.listing.subcategory,
            location=other_location,
            price=60000,
            description='Not visible to the original coordinator.',
        )
        unrelated = Inquiry.objects.create(
            listing=other_listing,
            customer_name='Unrelated Client',
            customer_phone='+237 600 00 00 13',
            message='Unrelated inquiry',
        )

        self.client.force_login(self.coord)
        response = self.client.get(reverse('inquiries:coordinator_inbox'))
        visible_ids = set(response.context['inquiries'].values_list('id', flat=True))
        self.assertIn(assigned.id, visible_ids)
        self.assertIn(owned_only.id, visible_ids)
        self.assertIn(both.id, visible_ids)
        self.assertNotIn(unrelated.id, visible_ids)
        self.assertEqual(len(visible_ids), len(response.context['inquiries']))

        thread_url = reverse('inquiries:inquiry_thread', kwargs={'inquiry_id': unrelated.id})
        self.assertEqual(self.client.get(thread_url).status_code, 403)

        staff = CustomUser.objects.create_user(
            email='staff.inbox@imovexa.cm',
            password='TestPassword123!',
            full_name='Inbox Support',
            role=CustomUser.Role.STAFF,
            status=CustomUser.Status.ACTIVE,
            is_active=True,
        )
        unrelated.assigned_to = staff
        unrelated.save(update_fields=['assigned_to'])
        self.client.force_login(staff)
        staff_response = self.client.get(reverse('inquiries:coordinator_inbox'))
        staff_ids = set(staff_response.context['inquiries'].values_list('id', flat=True))
        self.assertEqual(staff_ids, {unrelated.id})

        self.client.force_login(self.hod)
        hod_response = self.client.get(reverse('inquiries:coordinator_inbox'))
        hod_ids = set(hod_response.context['inquiries'].values_list('id', flat=True))
        self.assertIn(unrelated.id, hod_ids)
        self.assertIn(assigned.id, hod_ids)

    def test_inquiry_thread_access_is_limited_to_hod_assignee_and_listing_coordinator(self):
        inquiry = Inquiry.objects.create(
            listing=self.listing,
            customer_name='Client Test',
            customer_phone='+237 600 00 00 00',
            message='Test message',
        )
        url = reverse('inquiries:inquiry_thread', kwargs={'inquiry_id': inquiry.id})
        other_coordinator = CustomUser.objects.create_user(
            email='other.coordinator@imovexa.cm',
            password='TestPassword123!',
            full_name='Other Coordinator',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.ACTIVE,
            is_approved=True,
        )
        self.client.force_login(other_coordinator)
        self.assertEqual(self.client.get(url).status_code, 403)

        self.client.force_login(self.coord)
        self.assertEqual(self.client.get(url).status_code, 200)

        staff_member = CustomUser.objects.create_user(
            email='inquiry.staff@imovexa.cm',
            password='TestPassword123!',
            full_name='Inquiry Staff',
            role=CustomUser.Role.STAFF,
            status=CustomUser.Status.ACTIVE,
            is_approved=True,
        )
        inquiry.assigned_to = staff_member
        inquiry.save(update_fields=['assigned_to'])
        self.client.force_login(staff_member)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_inquiry_assignment_excludes_hod_and_unapproved_coordinators(self):
        unapproved_coordinator = CustomUser.objects.create_user(
            email='unapproved.coordinator@imovexa.cm',
            password='TestPassword123!',
            full_name='Unapproved Coordinator',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.ACTIVE,
            is_approved=False,
        )
        form = InquiryAssignmentForm()
        assignable_ids = set(
            form.fields['assigned_to'].queryset.values_list('id', flat=True)
        )
        self.assertIn(self.coord.id, assignable_ids)
        self.assertNotIn(self.hod.id, assignable_ids)
        self.assertNotIn(unapproved_coordinator.id, assignable_ids)

    def test_suspended_coordinator_cannot_preview_own_draft_listing(self):
        self.listing.status = Listing.Status.DRAFT
        self.listing.save(update_fields=['status'])
        url = reverse('catalog:listing_detail', kwargs={'slug': self.listing.slug})

        self.client.force_login(self.coord)
        self.assertEqual(self.client.get(url).status_code, 200)

        self.coord.status = CustomUser.Status.SUSPENDED
        self.coord.save(update_fields=['status'])
        self.client.force_login(self.coord)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_deleted_listing_inquiry_thread_uses_preserved_snapshot(self):
        inquiry = Inquiry.objects.create(
            listing=self.listing,
            customer_name='Historical Inquiry Client',
            customer_phone='+237 600 00 00 03',
            message='Conversation retained after listing deletion.',
        )
        listing_title = self.listing.title
        self.listing.delete()

        self.client.force_login(self.hod)
        response = self.client.get(
            reverse('inquiries:inquiry_thread', kwargs={'inquiry_id': inquiry.id})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, listing_title)
        self.assertContains(response, 'The listing is no longer available')

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
        IMOVEXA_SUPPORT_EMAIL='support@example.com',
    )
    def test_hod_can_assign_inquiry_to_staff(self):
        """HOD assigns an unassigned inquiry to a coordinator/staff member."""
        inquiry = Inquiry.objects.create(
            listing=self.listing,
            customer_name='Client Test',
            customer_phone='+237 600 00 00 00',
            customer_email='assignment.client@example.com',
            message='Test message',
            status=Inquiry.Status.NEW
        )

        self.client.force_login(self.hod)
        response = self.client.post(
            reverse('inquiries:inquiry_thread', kwargs={'inquiry_id': inquiry.id}),
            {
                'assign_inquiry': '1',
                'assigned_to': self.coord.id,
                'status': 'ASSIGNED',
            }
        )
        self.assertEqual(response.status_code, 302)
        inquiry.refresh_from_db()
        self.assertEqual(inquiry.assigned_to, self.coord)
        self.assertEqual(inquiry.assigned_by, self.hod)
        self.assertEqual(inquiry.status, Inquiry.Status.ASSIGNED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['assignment.client@example.com'])
        self.assertIn(inquiry.reference_number, mail.outbox[0].subject)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_public_staff_reply_is_persisted_and_emailed_to_customer(self):
        inquiry = Inquiry.objects.create(
            listing=self.listing,
            customer_name='Reply Client',
            customer_phone='+237 677 11 22 33',
            customer_email='reply.client@example.com',
            message='I would like to know more.',
            assigned_to=self.coord,
            status=Inquiry.Status.ASSIGNED,
        )
        self.client.force_login(self.coord)
        response = self.client.post(
            reverse('inquiries:inquiry_thread', kwargs={'inquiry_id': inquiry.id}),
            {'add_message': '1', 'message_text': 'The listing is available for a visit.'},
        )

        self.assertEqual(response.status_code, 302)
        saved_message = InquiryMessage.objects.get(inquiry=inquiry)
        self.assertFalse(saved_message.is_internal_note)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['reply.client@example.com'])
        self.assertIn(saved_message.message_text, mail.outbox[0].body)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_internal_note_is_persisted_without_customer_notification(self):
        inquiry = Inquiry.objects.create(
            listing=self.listing,
            customer_name='Internal Note Client',
            customer_phone='+237 677 11 22 34',
            customer_email='internal.client@example.com',
            message='I would like to know more.',
            assigned_to=self.coord,
            status=Inquiry.Status.ASSIGNED,
        )
        self.client.force_login(self.coord)
        response = self.client.post(
            reverse('inquiries:inquiry_thread', kwargs={'inquiry_id': inquiry.id}),
            {
                'add_message': '1',
                'message_text': 'Call the customer tomorrow.',
                'is_internal_note': 'on',
            },
        )

        self.assertEqual(response.status_code, 302)
        saved_message = InquiryMessage.objects.get(inquiry=inquiry)
        self.assertTrue(saved_message.is_internal_note)
        self.assertEqual(mail.outbox, [])

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_appointment_confirmation_sends_customer_notification_and_updates_tracking(self):
        inquiry = Inquiry.objects.create(
            listing=self.listing,
            customer_name='Appointment Email Client',
            customer_phone='+237 677 11 22 35',
            customer_email='appointment.client@example.com',
            message='I would like to visit.',
            assigned_to=self.coord,
            status=Inquiry.Status.ASSIGNED,
        )
        appointment = Appointment.objects.create(
            inquiry=inquiry,
            listing=self.listing,
            requested_date=timezone.localdate() + datetime.timedelta(days=2),
            requested_time='Morning (08:30 - 11:30)',
        )
        self.client.force_login(self.coord)
        response = self.client.post(
            reverse('inquiries:inquiry_thread', kwargs={'inquiry_id': inquiry.id}),
            {
                'update_appointment': '1',
                'status': Appointment.Status.CONFIRMED,
                'confirmed_date_time': timezone.localtime(
                    timezone.now() + datetime.timedelta(days=3)
                ).strftime('%Y-%m-%dT%H:%M'),
                'staff_notes': '',
            },
        )

        self.assertEqual(response.status_code, 302)
        appointment.refresh_from_db()
        inquiry.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.CONFIRMED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['appointment.client@example.com'])
        self.assertIn(appointment.get_status_display(), mail.outbox[0].body)
        self.assertGreater(inquiry.updated_at, inquiry.created_at)

    def test_hod_customer_followup_and_one_time_rating_on_dashboard(self):
        """HOD can send a satisfaction survey after completion and customer ratings appear on HOD dashboard."""
        inquiry = Inquiry.objects.create(
            listing=self.listing,
            customer_name='Satisfied Client',
            customer_phone='+237 677 11 22 33',
            customer_email='client@example.com',
            message='Thanks for the tour.',
            assigned_to=self.coord,
            status=Inquiry.Status.RESOLVED,
        )
        self.client.force_login(self.hod)
        issue_resp = self.client.post(
            reverse('inquiries:inquiry_thread', kwargs={'inquiry_id': inquiry.id}),
            {'issue_rating': '1'},
        )
        self.assertRedirects(issue_resp, reverse('inquiries:inquiry_thread', kwargs={'inquiry_id': inquiry.id}))
        rating = CustomerRating.objects.get(inquiry=inquiry)
        self.assertEqual(rating.agent, self.coord)
        self.assertEqual(len(mail.outbox), 1)

        # Customer submits rating anonymously
        self.client.logout()
        rate_url = reverse('inquiries:customer_rating', kwargs={'token': rating.token})
        submit_resp = self.client.post(rate_url, {
            'score': 5,
            'feedback': 'Very responsive and professional agent.',
        })
        self.assertEqual(submit_resp.status_code, 200)
        rating.refresh_from_db()
        self.assertTrue(rating.is_submitted)
        self.assertEqual(rating.score, 5)

        # One-time token cannot be reused
        reuse_resp = self.client.get(rate_url)
        self.assertEqual(reuse_resp.status_code, 410)

        # Rating appears on HOD dashboard
        self.client.force_login(self.hod)
        dash_resp = self.client.get(reverse('dashboard:hod_dashboard'))
        self.assertContains(dash_resp, '5/5')
        self.assertContains(dash_resp, self.coord.full_name)
