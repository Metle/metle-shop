from unittest.mock import patch

from django.contrib.admin.sites import AdminSite
from django.contrib.messages import get_messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.middleware import SessionMiddleware
from django.core import mail
from django.test import RequestFactory, TestCase, override_settings

from accounts.models import Customer
from store.models import Product

from .admin import PurchaseLogAdmin
from .models import Order, OrderItem, PurchaseLogOrder


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class StatusUpdateEmailTests(TestCase):
    """The customer is emailed when an order is processed to a fulfilment status."""

    def setUp(self):
        self.customer = Customer.objects.create(email='buyer@example.com', full_name='Buyer One')
        self.product = Product.objects.create(name='Serum', sku='serum-1', price='10.00')
        self.order = Order.objects.create(
            customer=self.customer,
            email=self.customer.email,
            full_name=self.customer.full_name,
            status='in progress',
        )
        OrderItem.objects.create(
            order=self.order, product=self.product, quantity=1, unit_price='10.00'
        )

    def _transition_to(self, status):
        # Emails are sent via transaction.on_commit, so capture/execute them.
        with self.captureOnCommitCallbacks(execute=True):
            self.order.status = status
            self.order.save(update_fields=['status'])

    def test_ready_for_pickup_emails_the_customer(self):
        self._transition_to('ready for pickup')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['buyer@example.com'])

    def test_delivery_scheduled_emails_the_customer(self):
        self._transition_to('delivery scheduled')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['buyer@example.com'])

    def test_no_email_for_non_fulfilment_statuses(self):
        self._transition_to('completed')
        self.assertEqual(len(mail.outbox), 0)

    def test_email_not_resent_without_status_change(self):
        self._transition_to('ready for pickup')
        mail.outbox.clear()
        # Saving again without changing the status must not resend.
        with self.captureOnCommitCallbacks(execute=True):
            self.order.save(update_fields=['status'])
        self.assertEqual(len(mail.outbox), 0)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class AdminEmailFailureWarningTests(TestCase):
    """The processing admin surfaces a warning when the customer email fails."""

    def setUp(self):
        self.admin = PurchaseLogAdmin(PurchaseLogOrder, AdminSite())
        self.customer = Customer.objects.create(email='buyer@example.com', full_name='Buyer One')
        self.product = Product.objects.create(name='Serum', sku='serum-1', price='10.00')
        self.order = Order.objects.create(
            customer=self.customer,
            email=self.customer.email,
            full_name=self.customer.full_name,
            status='in progress',
        )
        OrderItem.objects.create(
            order=self.order, product=self.product, quantity=1, unit_price='10.00'
        )

    def _request(self):
        request = RequestFactory().post('/admin/orders/purchaselogorder/1/change/')
        SessionMiddleware(lambda r: r).process_request(request)
        request.session.save()
        setattr(request, '_messages', FallbackStorage(request))
        return request

    def _save_status(self, request):
        obj = PurchaseLogOrder.objects.get(pk=self.order.pk)
        obj.status = 'ready for pickup'
        with self.captureOnCommitCallbacks(execute=True):
            self.admin.save_model(request, obj, form=None, change=True)

    def test_warns_when_email_fails(self):
        request = self._request()
        with patch('orders.emails._send', return_value=False):
            self._save_status(request)
        warnings = [m.message for m in get_messages(request)]
        self.assertTrue(any('could not be sent' in m for m in warnings), warnings)

    def test_no_warning_when_email_succeeds(self):
        request = self._request()
        with patch('orders.emails._send', return_value=True):
            self._save_status(request)
        warnings = [m.message for m in get_messages(request)]
        self.assertFalse(any('could not be sent' in m for m in warnings), warnings)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class AdminResendEmailTests(TestCase):
    """The change-page button (re)sends the customer email on demand."""

    def setUp(self):
        self.admin = PurchaseLogAdmin(PurchaseLogOrder, AdminSite())
        self.customer = Customer.objects.create(email='buyer@example.com', full_name='Buyer One')
        self.product = Product.objects.create(name='Serum', sku='serum-1', price='10.00')
        self.order = Order.objects.create(
            customer=self.customer,
            email=self.customer.email,
            full_name=self.customer.full_name,
            status='in progress',
        )
        OrderItem.objects.create(
            order=self.order, product=self.product, quantity=1, unit_price='10.00'
        )
        mail.outbox.clear()

    def _post_request(self):
        request = RequestFactory().post(f'/admin/orders/purchaselogorder/{self.order.pk}/resend-email/')
        SessionMiddleware(lambda r: r).process_request(request)
        request.session.save()
        setattr(request, '_messages', FallbackStorage(request))
        return request

    def test_resend_sends_email_and_reports_success(self):
        self.order.status = 'ready for pickup'
        self.order.save(update_fields=['status'])
        mail.outbox.clear()  # drop the (uncommitted) transition email
        request = self._post_request()
        self.admin.resend_email(request, self.order.pk)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['buyer@example.com'])
        msgs = [m.message for m in get_messages(request)]
        self.assertTrue(any('resent to' in m for m in msgs), msgs)

    def test_resend_warns_for_non_fulfilment_status(self):
        request = self._post_request()  # order is still 'in progress'
        self.admin.resend_email(request, self.order.pk)
        self.assertEqual(len(mail.outbox), 0)
        msgs = [m.message for m in get_messages(request)]
        self.assertTrue(any('only available' in m for m in msgs), msgs)
