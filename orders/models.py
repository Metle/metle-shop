from django.db import IntegrityError, models, transaction
from django.utils import timezone

from accounts.models import Customer
from store.models import Product


class PickupLocation(models.Model):
    """Catalogue of pick-up points the shop owner can fill from the admin."""

    name = models.CharField(max_length=200)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(
        default=True, help_text='Only active locations are offered at checkout.'
    )
    sort_order = models.PositiveIntegerField(
        default=0, help_text='Lower numbers are shown first.'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('sort_order', 'name')

    def __str__(self) -> str:
        return self.name


class Order(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('in progress', 'In progress'),
        ('ready for pickup', 'Ready for pickup'),
        ('delivery scheduled', 'Delivery scheduled'),
        ('completed', 'Completed'),
        ('canceled', 'Canceled'),
    ]

    customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True)
    order_number = models.CharField(max_length=13, unique=True, editable=False, blank=True)
    email = models.EmailField()
    full_name = models.CharField(max_length=200)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    delivery_option = models.CharField(max_length=20, blank=True)
    pickup_location = models.ForeignKey(
        PickupLocation, on_delete=models.SET_NULL, null=True, blank=True, related_name='orders'
    )
    # Snapshot of the chosen pick-up point at order time, kept so the order
    # record survives catalogue edits/deletions (same pattern as OrderItem.unit_price).
    pickup_location_name = models.CharField(max_length=200, blank=True)
    delivery_address = models.TextField(blank=True)
    payment_option = models.CharField(max_length=20, blank=True)
    # Snapshot of the currency the customer was shopping in at order time, so
    # emails/totals stay accurate even if they later change their preference.
    currency = models.CharField(max_length=8, blank=True)
    window_start = models.DateTimeField(
        null=True, blank=True, help_text='Start of the pickup or delivery time window.'
    )
    window_end = models.DateTimeField(
        null=True, blank=True, help_text='End of the pickup or delivery time window.'
    )
    discount = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.order_number or f"Order {self.id}"

    @classmethod
    def _generate_next_order_number(cls) -> str:
        year = timezone.now().year
        prefix = f"00{year}"
        last_order_number = (
            cls.objects.filter(order_number__startswith=prefix)
            .order_by('-order_number')
            .values_list('order_number', flat=True)
            .first()
        )
        last_increment = int(last_order_number[-4:]) if last_order_number else 0
        return f"{prefix}{last_increment + 1:04d}"

    def record_purchase_log(self):
        """Snapshot purchased quantities into the stock-tracking log.

        Idempotent: does nothing if this order already has logs, so it is safe
        to call both at order creation and on later status transitions.
        """
        if self.purchase_logs.exists():
            return
        items = self.items.select_related('product')
        if not items.exists():
            return
        with transaction.atomic():
            PurchaseLog.objects.bulk_create(
                [
                    PurchaseLog(order=self, product=item.product, quantity=item.quantity)
                    for item in items
                ]
            )

    def save(self, *args, **kwargs):
        previous_status = None
        if self.pk:
            previous_status = Order.objects.filter(pk=self.pk).values_list('status', flat=True).first()

        if self._state.adding and not self.order_number:
            for _ in range(10):
                self.order_number = self._generate_next_order_number()
                try:
                    with transaction.atomic():
                        super().save(*args, **kwargs)
                    break
                except IntegrityError:
                    self.order_number = ''
            else:
                raise
        else:
            super().save(*args, **kwargs)

        if self.status == 'in progress' and previous_status != 'in progress':
            self.record_purchase_log()

        if self.status in ('ready for pickup', 'delivery scheduled') and previous_status != self.status:
            from .emails import send_status_update
            transaction.on_commit(lambda: send_status_update(self))


class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name='items', on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)

    def line_total(self):
        return self.quantity * self.unit_price


class PurchaseLog(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='purchase_logs')
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Order {self.order_id} - {self.product} ({self.quantity})"


class PurchaseLogOrder(Order):
    """Proxy of Order used to drive an order-centric purchase-log admin view."""

    class Meta:
        proxy = True
        verbose_name = 'Purchase log'
        verbose_name_plural = 'Purchase logs'


class EmailTemplate(models.Model):
    KEY_CHOICES = [
        ('new_order', 'New order (to shop owner)'),
        ('ready for pickup', 'Status: ready for pickup (to customer)'),
        ('delivery scheduled', 'Status: delivery scheduled (to customer)'),
    ]

    key = models.CharField(max_length=50, unique=True, choices=KEY_CHOICES)
    subject = models.CharField(max_length=255)
    body = models.TextField(
        help_text=(
            'HTML email body. Django template placeholders are available: '
            '{{ order.order_number }}, {{ order.full_name }}, {{ order.email }}, '
            '{{ order.delivery_option }}, {{ order.delivery_address }}, '
            '{{ order.pickup_location_name }}, {{ order.payment_option }}, '
            '{{ order.window_start }}, {{ order.window_end }}, {{ total }}, and '
            '{% for item in items %}{{ item.product.name }} x {{ item.quantity }}{% endfor %}. '
            'Amount due in each currency: '
            '{% for p in prices %}{{ p.code }} {{ p.symbol }}{{ p.amount }}{% endfor %}. '
            'Dates can be formatted, e.g. {{ order.window_start|date:"D j M Y, H:i" }}.'
        )
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return self.get_key_display()
