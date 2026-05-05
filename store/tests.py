from decimal import Decimal
from urllib.parse import quote
from unittest.mock import Mock, patch

from django.contrib import admin
from django.contrib.admin.models import ADDITION, LogEntry
from django.contrib.auth.models import User
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.middleware import SessionMiddleware
from django.core import mail
from django.test import TestCase
from django.test import RequestFactory, override_settings
from django.urls import reverse

from .forms import CheckoutForm
from .admin import OrderAdmin
from .models import Category, ContactMessage, Order, OrderItem, OrderPaymentUpdate, OrderStatusUpdate, Product, Review, SavedAddress, SupportReply, WishlistItem


class ReviewSystemTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name='Gadgets', slug='gadgets')
        self.product = Product.objects.create(
            name='Smart Lamp',
            price=Decimal('19.99'),
            category=self.category,
            description='A bright desk lamp.',
        )
        self.user = User.objects.create_user(username='reviewer', password='pass12345')

    def test_authenticated_user_can_create_review_and_update_summary(self):
        self.client.login(username='reviewer', password='pass12345')

        response = self.client.post(
            reverse('product_detail', args=[self.product.pk]),
            {'rating': '5', 'comment': 'Great lamp.'},
        )

        self.assertEqual(response.status_code, 302)

        self.assertEqual(self.product.reviews_count, 1)
        self.assertEqual(self.product.rating, Decimal('5.0'))

        review = Review.objects.get(product=self.product, user=self.user)
        self.assertEqual(review.rating, 5)
        self.assertEqual(review.comment, 'Great lamp.')

    def test_authenticated_user_updates_existing_review_instead_of_creating_duplicate(self):
        Review.objects.create(
            product=self.product,
            user=self.user,
            user_name='reviewer',
            rating=2,
            comment='It was okay.',
        )

        self.product.refresh_from_db()
        self.assertEqual(self.product.reviews_count, 3)
        self.assertEqual(self.product.rating, Decimal('3.3'))

        self.client.login(username='reviewer', password='pass12345')
        response = self.client.post(
            reverse('product_detail', args=[self.product.pk]),
            {'rating': '5', 'comment': 'Actually, it is excellent.'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(Review.objects.filter(product=self.product, user=self.user).count(), 1)

        self.product.refresh_from_db()
        self.assertEqual(self.product.reviews_count, 3)
        self.assertEqual(self.product.rating, Decimal('4.3'))

    def test_blank_comment_is_rejected(self):
        self.client.login(username='reviewer', password='pass12345')

        response = self.client.post(
            reverse('product_detail', args=[self.product.pk]),
            {'rating': '5', 'comment': '   '},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Review.objects.filter(product=self.product, user=self.user).exists())

        self.product.refresh_from_db()
        self.assertEqual(self.product.reviews_count, 2)
        self.assertEqual(self.product.rating, Decimal('4.0'))


class OrderTrackingTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name='Home', slug='home')
        self.product = Product.objects.create(
            name='Desk Lamp',
            price=Decimal('29.99'),
            category=self.category,
            rating=Decimal('4.5'),
            reviews_count=10,
            image='https://example.com/lamp.jpg',
            description='A helpful lamp.',
        )
        self.owner = User.objects.create_user(
            username='owner',
            email='owner@example.com',
            password='pass12345',
        )
        self.owner_order = Order.objects.create(
            user=self.owner,
            email='owner@example.com',
            first_name='Owner',
            last_name='User',
            address='45 Oak Street',
            city='Austin',
            zip_code='73301',
            country='USA',
            total=Decimal('29.99'),
            status='processing',
            tracking_number='CUR1111111',
        )
        OrderItem.objects.create(
            order=self.owner_order,
            product=self.product,
            product_name=self.product.name,
            price=self.product.price,
            quantity=1,
        )
        self.guest_order = Order.objects.create(
            user=None,
            email='guest@example.com',
            first_name='Guest',
            last_name='Buyer',
            address='123 Market Street',
            city='Boston',
            zip_code='02110',
            country='USA',
            total=Decimal('29.99'),
            status='cancelled',
            tracking_number='CUR2222222',
        )
        OrderItem.objects.create(
            order=self.guest_order,
            product=self.product,
            product_name=self.product.name,
            price=self.product.price,
            quantity=1,
        )

    def test_guest_lookup_requires_email(self):
        response = self.client.post(
            reverse('order_tracking'),
            {'tracking_number': self.guest_order.tracking_number},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Please enter the email used for the order.')
        self.assertIsNone(response.context['order'])

    def test_guest_lookup_shows_order_contact_and_handles_cancelled_orders(self):
        response = self.client.post(
            reverse('order_tracking'),
            {
                'tracking_number': self.guest_order.tracking_number,
                'email': self.guest_order.email,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['order'].pk, self.guest_order.pk)
        self.assertFalse(response.context['can_view_sensitive_details'])
        self.assertTrue(response.context['is_cancelled'])
        self.assertEqual(len(response.context['order_steps']), 0)
        self.assertContains(response, self.guest_order.email)
        self.assertContains(response, 'No shipping address is required for this order.')
        self.assertNotContains(response, '123 Market Street')

    def test_authenticated_owner_can_track_and_see_order_contact(self):
        self.client.login(username='owner', password='pass12345')

        response = self.client.post(
            reverse('order_tracking'),
            {'tracking_number': self.owner_order.tracking_number},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['order'].pk, self.owner_order.pk)
        self.assertTrue(response.context['can_view_sensitive_details'])
        self.assertFalse(response.context['is_cancelled'])
        self.assertGreater(len(response.context['order_steps']), 0)
        self.assertContains(response, self.owner_order.email)
        self.assertContains(response, 'No shipping address is required for this order.')
        self.assertNotContains(response, '45 Oak Street')
        self.assertNotContains(response, 'Austin')


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class OrderStatusWorkflowTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name='Accessories', slug='accessories')
        self.product = Product.objects.create(
            name='Travel Mug',
            price=Decimal('14.99'),
            category=self.category,
            rating=Decimal('4.2'),
            reviews_count=5,
            image='https://example.com/mug.jpg',
            description='A durable mug.',
        )
        self.customer = User.objects.create_user(
            username='customer',
            email='customer@example.com',
            password='pass12345',
        )
        self.admin_user = User.objects.create_user(
            username='staff',
            email='staff@example.com',
            password='pass12345',
            is_staff=True,
            is_superuser=True,
        )
        self.order = Order.objects.create(
            user=self.customer,
            email='customer@example.com',
            first_name='Casey',
            last_name='Buyer',
            address='1 Main Street',
            city='Denver',
            zip_code='80202',
            country='USA',
            total=Decimal('14.99'),
        )
        OrderItem.objects.create(
            order=self.order,
            product=self.product,
            product_name=self.product.name,
            price=self.product.price,
            quantity=1,
        )
        mail.outbox.clear()
        self.factory = RequestFactory()

    def _admin_request(self):
        request = self.factory.post('/admin/store/order/')
        SessionMiddleware(lambda req: None).process_request(request)
        request.session.save()
        request.user = self.admin_user
        request._messages = FallbackStorage(request)
        return request

    def test_order_creation_records_initial_history_and_notifies_customer(self):
        order = Order.objects.create(
            user=None,
            email='new@example.com',
            first_name='New',
            last_name='Customer',
            address='99 Elm Street',
            city='Seattle',
            zip_code='98101',
            country='USA',
            total=Decimal('29.99'),
        )

        history = order.status_updates.get()
        payment_history = order.payment_updates.get()

        self.assertEqual(OrderStatusUpdate.objects.filter(order=order).count(), 1)
        self.assertEqual(OrderPaymentUpdate.objects.filter(order=order).count(), 1)
        self.assertIsNone(history.previous_status)
        self.assertEqual(history.new_status, 'pending')
        self.assertIsNotNone(history.customer_notified_at)
        self.assertIsNone(payment_history.customer_notified_at)
        self.assertEqual(payment_history.new_status, 'pending')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(order.tracking_number, mail.outbox[0].subject)

    def test_transition_status_records_history_and_updates_tracking_page(self):
        self.order.transition_status('shipped', actor=self.admin_user, note='Packed and dispatched.')
        self.order.refresh_from_db()

        self.assertEqual(self.order.status, 'shipped')
        self.assertEqual(self.order.status_updates.count(), 2)
        update = self.order.status_updates.last()
        self.assertEqual(update.previous_status, 'pending')
        self.assertEqual(update.new_status, 'shipped')
        self.assertEqual(update.changed_by, self.admin_user)
        self.assertIsNotNone(update.customer_notified_at)
        self.assertEqual(len(mail.outbox), 1)

        response = self.client.post(
            reverse('order_tracking'),
            {'tracking_number': self.order.tracking_number, 'email': self.order.email},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Status History')
        self.assertContains(response, 'Packed and dispatched.')
        self.assertContains(response, 'Shipped')

    def test_admin_action_updates_selected_orders(self):
        order_admin = OrderAdmin(Order, admin.site)
        order_admin.mark_delivered(self._admin_request(), Order.objects.filter(pk=self.order.pk))

        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'delivered')
        self.assertEqual(self.order.status_updates.count(), 2)
        self.assertEqual(self.order.status_updates.last().new_status, 'delivered')
        self.assertEqual(len(mail.outbox), 1)


class CheckoutMobilePromptTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name='Home', slug='home')
        self.product = Product.objects.create(
            name='Desk Lamp',
            price=Decimal('29.99'),
            category=self.category,
            rating=Decimal('4.5'),
            reviews_count=10,
            image='https://example.com/lamp.jpg',
            description='A helpful lamp.',
        )

    def _seed_cart(self):
        session = self.client.session
        session['cart'] = {
            str(self.product.id): {
                'id': self.product.id,
                'name': self.product.name,
                'price': str(self.product.price),
                'image': self.product.image,
                'quantity': 1,
            }
        }
        session.save()

    def test_checkout_requires_email(self):
        self._seed_cart()

        response = self.client.post(
            reverse('checkout'),
            {
                'email': '',
                'phone_number': '0771234567',
                'payment_method': 'ecocash',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Please enter your email address.')
        self.assertEqual(Order.objects.count(), 0)

    def test_checkout_form_includes_all_mobile_wallets(self):
        form = CheckoutForm()
        choices = dict(form.fields['payment_method'].choices)

        self.assertEqual(choices['ecocash'], 'EcoCash')
        self.assertEqual(choices['onemoney'], 'OneMoney')
        self.assertEqual(choices['innbucks'], 'InnBucks')
        self.assertEqual(choices['omari'], "O'mari")

    @override_settings(PAYNOW_MERCHANT_EMAIL='merchant@example.com')
    @patch('store.views.Paynow')
    def test_checkout_sends_mobile_prompt(self, mock_paynow_class):
        self._seed_cart()

        paynow = Mock()
        payment = Mock()
        payment.items = []
        payment.add.side_effect = lambda title, amount: payment.items.append([title, amount])
        response_payload = Mock(success=True, poll_url='https://paynow.example/poll')
        def create_payment(reference, auth_email):
            payment.reference = reference
            payment.auth_email = auth_email
            return payment

        paynow.create_payment.side_effect = create_payment
        paynow.send_mobile.return_value = response_payload
        mock_paynow_class.return_value = paynow

        response = self.client.post(
            reverse('checkout'),
            {
                'email': 'ava@example.com',
                'phone_number': '0771234567',
                'payment_method': 'ecocash',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('paynow_return'), response.url)
        self.assertIn('reference=', response.url)
        order = Order.objects.get()
        self.assertEqual(order.payment_method, 'ecocash')
        self.assertEqual(order.payment_status, 'pending')
        self.assertEqual(order.payment_phone, '263771234567')
        self.assertEqual(order.payment_reference, order.tracking_number)
        self.assertEqual(order.first_name, '')
        self.assertEqual(order.last_name, '')
        self.assertEqual(order.address, '')
        self.assertEqual(order.city, '')
        self.assertEqual(order.zip_code, '')
        self.assertEqual(order.country, '')
        self.assertEqual(order.paynow_poll_url, 'https://paynow.example/poll')
        self.assertEqual(order.status_updates.count(), 1)
        self.assertEqual(order.payment_updates.count(), 1)
        self.assertEqual(order.payment_updates.first().new_status, 'pending')
        self.assertIsNone(order.payment_updates.first().customer_notified_at)
        paynow.create_payment.assert_called_once_with(order.tracking_number, 'merchant@example.com')
        paynow.send_mobile.assert_called_once()
        sent_payment, sent_phone, sent_method = paynow.send_mobile.call_args.args
        self.assertEqual(sent_phone, '263771234567')
        self.assertEqual(sent_method, 'ecocash')
        self.assertEqual(payment.reference, order.tracking_number)
        self.assertEqual(sent_payment.reference, order.tracking_number)
        self.assertEqual(sent_payment.auth_email, 'merchant@example.com')
        payment.add.assert_called_once_with('Order Items', float(order.total))
        self.assertEqual(payment.items[0][0], 'Order Items')

    @patch('store.views.Paynow')
    def test_checkout_rejects_invalid_mobile_number(self, mock_paynow_class):
        self._seed_cart()

        response = self.client.post(
            reverse('checkout'),
            {
                'email': 'ava@example.com',
                'phone_number': 'abc123',
                'payment_method': 'ecocash',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Enter a valid Zimbabwe mobile number')
        self.assertEqual(Order.objects.count(), 0)
        mock_paynow_class.assert_not_called()

    def test_admin_can_confirm_mobile_payment(self):
        admin_user = User.objects.create_user(
            username='adminpayment',
            email='adminpayment@example.com',
            password='pass12345',
            is_staff=True,
            is_superuser=True,
        )
        order = Order.objects.create(
            user=None,
            email='ava@example.com',
            first_name='Ava',
            last_name='Buyer',
            address='10 River Road',
            city='Harare',
            zip_code='00000',
            country='Zimbabwe',
            total=Decimal('29.99'),
            payment_phone='0771234567',
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            product_name=self.product.name,
            price=self.product.price,
            quantity=1,
        )
        mail.outbox.clear()

        order.mark_payment_paid(actor=admin_user, note='Verified in mobile payment dashboard.')
        order.refresh_from_db()

        self.assertEqual(order.payment_status, 'paid')
        self.assertEqual(order.payment_updates.count(), 2)
        update = order.payment_updates.last()
        self.assertEqual(update.previous_status, 'pending')
        self.assertEqual(update.new_status, 'paid')
        self.assertEqual(update.changed_by, admin_user)
        self.assertIsNotNone(update.customer_notified_at)
        self.assertEqual(len(mail.outbox), 1)

        response = self.client.post(
            reverse('order_tracking'),
            {'tracking_number': order.tracking_number, 'email': order.email},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Payment History')
        self.assertContains(response, 'Paid')


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class ContactAndWishlistTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name='Gadgets', slug='gadgets')
        self.product = Product.objects.create(
            name='Smart Speaker',
            price=Decimal('49.99'),
            category=self.category,
            rating=Decimal('4.7'),
            reviews_count=12,
            image='https://example.com/speaker.jpg',
            description='A smart speaker.',
        )
        self.user = User.objects.create_user(
            username='shopper',
            email='shopper@example.com',
            password='pass12345',
        )
        mail.outbox.clear()

    def test_contact_form_saves_message_and_emails_support(self):
        response = self.client.post(
            reverse('contact'),
            {
                'name': 'Jamie Customer',
                'email': 'jamie@example.com',
                'subject': 'Order Issue',
                'message': 'My order has not arrived yet.',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(ContactMessage.objects.count(), 1)
        message = ContactMessage.objects.get()
        self.assertTrue(message.reference_code)
        self.assertEqual(message.status, 'open')
        self.assertEqual(message.replies.count(), 1)
        self.assertEqual(SupportReply.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Order Issue', mail.outbox[0].subject)

    def test_guest_can_continue_support_chat_and_reply(self):
        start_response = self.client.post(
            reverse('contact'),
            {
                'name': 'Jamie Customer',
                'email': 'jamie@example.com',
                'subject': 'Order Issue',
                'message': 'My order has not arrived yet.',
            },
        )

        thread = ContactMessage.objects.get()
        self.assertEqual(start_response.status_code, 302)

        lookup_response = self.client.get(
            reverse('support_thread', args=[thread.reference_code]),
            {'email': thread.email},
        )
        self.assertEqual(lookup_response.status_code, 200)

        reply_response = self.client.post(
            reverse('support_thread', args=[thread.reference_code]),
            {
                'action': 'reply',
                'email': thread.email,
                'message': 'Adding another detail from the customer side.',
            },
            follow=True,
        )

        self.assertEqual(reply_response.status_code, 200)
        self.assertEqual(thread.replies.count(), 2)
        thread.refresh_from_db()
        self.assertEqual(thread.status, 'open')

    def test_logged_in_user_can_start_support_chat_without_code(self):
        self.client.login(username='shopper', password='pass12345')

        response = self.client.post(
            reverse('support'),
            {
                'action': 'start_chat',
                'subject': 'Order Issue',
                'message': 'I need help with my order.',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Your Live Chat')
        self.assertNotContains(response, 'Chat Code')
        self.assertEqual(ContactMessage.objects.filter(user=self.user).count(), 1)
        thread = ContactMessage.objects.get(user=self.user)
        self.assertEqual(thread.subject, 'Order Issue')
        self.assertEqual(thread.status, 'open')
        self.assertEqual(thread.replies.count(), 1)
        self.assertEqual(thread.replies.first().message, 'I need help with my order.')
        self.assertEqual(len(mail.outbox), 1)

    def test_logged_in_user_can_add_and_remove_wishlist_item(self):
        self.client.login(username='shopper', password='pass12345')

        add_response = self.client.post(
            reverse('wishlist_toggle', args=[self.product.pk]),
            {'next': reverse('wishlist')},
        )
        self.assertEqual(add_response.status_code, 302)
        self.assertTrue(WishlistItem.objects.filter(user=self.user, product=self.product).exists())

        remove_response = self.client.post(
            reverse('wishlist_toggle', args=[self.product.pk]),
            {'next': reverse('wishlist')},
        )
        self.assertEqual(remove_response.status_code, 302)
        self.assertFalse(WishlistItem.objects.filter(user=self.user, product=self.product).exists())


class AddressAndDashboardTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name='Home', slug='home')
        self.product = Product.objects.create(
            name='Desk Lamp',
            price=Decimal('29.99'),
            category=self.category,
            rating=Decimal('4.5'),
            reviews_count=10,
            image='https://example.com/lamp.jpg',
            description='A helpful lamp.',
        )
        self.user = User.objects.create_user(
            username='addressuser',
            email='address@example.com',
            password='pass12345',
        )
        self.staff_user = User.objects.create_user(
            username='ops',
            email='ops@example.com',
            password='pass12345',
            is_staff=True,
            is_superuser=True,
        )

    def _seed_cart(self):
        session = self.client.session
        session['cart'] = {
            str(self.product.id): {
                'id': self.product.id,
                'name': self.product.name,
                'price': str(self.product.price),
                'image': self.product.image,
                'quantity': 1,
            }
        }
        session.save()

    def test_checkout_prefills_email_and_payment_fields(self):
        self.client.login(username='addressuser', password='pass12345')
        SavedAddress.objects.create(
            user=self.user,
            label='Home',
            full_name='Ava Buyer',
            phone='0771234567',
            address_line1='10 River Road',
            address_line2='Apt 3',
            city='Harare',
            zip_code='00000',
            country='Zimbabwe',
            is_default=True,
        )
        self._seed_cart()

        response = self.client.get(reverse('checkout'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'address@example.com')
        self.assertContains(response, 'Mobile Number')
        self.assertContains(response, 'Payment Method')
        self.assertNotContains(response, '10 River Road')
        self.assertNotContains(response, 'Harare')

    def test_admin_index_resolves_support_message(self):
        support_message = ContactMessage.objects.create(
            name='Jamie Customer',
            email='jamie@example.com',
            subject='Order Issue',
            message='Please help.',
        )
        SupportReply.objects.create(
            thread=support_message,
            sender_name='Jamie Customer',
            sender_role='customer',
            message='Please help.',
        )
        self.client.login(username='ops', password='pass12345')

        response = self.client.post(
            reverse('admin:index'),
            {'action': 'resolve_chat', 'thread_id': support_message.id},
        )

        self.assertEqual(response.status_code, 302)
        support_message.refresh_from_db()
        self.assertEqual(support_message.status, 'resolved')
        self.assertEqual(support_message.replies.count(), 1)

    def test_admin_index_handles_activity_entries_without_content_type(self):
        LogEntry.objects.create(
            user=self.staff_user,
            content_type=None,
            object_id=None,
            object_repr='Legacy import',
            action_flag=ADDITION,
            change_message='Imported from CSV.',
        )

        self.client.login(username='ops', password='pass12345')

        response = self.client.get(reverse('admin:index'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Unknown content')

    def test_popup_pages_keep_the_standard_admin_shell(self):
        self.client.login(username='ops', password='pass12345')

        response = self.client.get(f"{reverse('admin:store_category_add')}?_popup=1")

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'curated-admin-shell')


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class AccountFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='accountuser',
            email='account@example.com',
            password='OldPass12345',
            first_name='Ava',
            last_name='Buyer',
        )

    def test_account_redirects_anonymous_users_to_login(self):
        response = self.client.get(reverse('account'))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, f"{reverse('login')}?next={quote(reverse('account'))}")

    def test_register_requires_email(self):
        response = self.client.post(
            reverse('register'),
            {
                'username': 'newbuyer',
                'password': 'Secret12345',
                'full_name': 'New Buyer',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Email address is required')
        self.assertFalse(User.objects.filter(username='newbuyer').exists())

    def test_register_creates_account_with_email(self):
        response = self.client.post(
            reverse('register'),
            {
                'username': 'freshbuyer',
                'email': 'fresh@example.com',
                'password': 'Secret12345',
                'full_name': 'Fresh Buyer',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(username='freshbuyer', email='fresh@example.com').exists())
        self.assertEqual(response.url, reverse('account'))

    def test_password_reset_flow_allows_setting_a_new_password(self):
        response = self.client.post(reverse('password_reset'), {'email': self.user.email})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)

        reset_url = next(
            line for line in mail.outbox[0].body.splitlines()
            if line.startswith('http://testserver/')
        )
        reset_path = reset_url.removeprefix('http://testserver')

        response = self.client.get(reset_path)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.endswith('/set-password/'))
        set_password_path = response.url

        response = self.client.get(set_password_path)
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            set_password_path,
            {
                'new_password1': 'NewPass12345',
                'new_password2': 'NewPass12345',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Password updated')
        self.assertTrue(self.client.login(username='accountuser', password='NewPass12345'))

    def test_logout_is_post_only(self):
        self.client.login(username='accountuser', password='OldPass12345')

        response = self.client.post(reverse('logout'))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('home'))
        self.assertEqual(self.client.get(reverse('account')).status_code, 302)
