from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from accounts.models import Customer
from cart.models import Cart, CartItem
from store.models import CurrencyRate, Product

from .emails import send_order_notification
from .forms import CheckoutForm
from .models import Order, OrderItem, PickupLocation

def _get_or_create_cart(request):
    if not request.session.session_key:
        request.session.create()
    session_key = request.session.session_key
    customer_id = request.session.get('customer_id')
    customer = Customer.objects.filter(id=customer_id).first() if customer_id else None
    cart, _ = Cart.objects.get_or_create(session_key=session_key, defaults={'customer': customer})
    if customer and cart.customer_id is None:
        cart.customer = customer
        cart.save(update_fields=['customer'])
    return cart


def checkout(request):
    cart = _get_or_create_cart(request)
    items = cart.items.select_related('product')
    if not items.exists():
        return redirect(reverse('cart_detail'))

    customer = None
    if request.session.get('customer_id'):
        customer = Customer.objects.filter(id=request.session.get('customer_id')).first()

    if request.method == 'POST':
        form = CheckoutForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                customer, _ = Customer.objects.get_or_create(
                    email=form.cleaned_data['email'],
                    defaults={'full_name': form.cleaned_data['full_name']},
                )
                if customer.full_name != form.cleaned_data['full_name']:
                    customer.full_name = form.cleaned_data['full_name']
                    customer.save(update_fields=['full_name'])

                delivery_option = form.cleaned_data['delivery_option']
                delivery_address = (
                    form.cleaned_data['delivery_address'].strip()
                    if delivery_option == 'delivery'
                    else ''
                )
                pickup_location = (
                    form.cleaned_data['pickup_location']
                    if delivery_option == 'pick-up'
                    else None
                )

                order = Order.objects.create(
                    customer=customer,
                    email=customer.email,
                    full_name=customer.full_name,
                    status='pending',
                    delivery_option=delivery_option,
                    pickup_location=pickup_location,
                    pickup_location_name=pickup_location.name if pickup_location else '',
                    delivery_address=delivery_address,
                    payment_option=form.cleaned_data['payment_option'],
                    currency=request.session.get('currency', 'USD'),
                )

                # Remember the chosen pick-up point as the customer's default
                # so it is pre-selected on their next order.
                if pickup_location and customer.default_pickup_location_id != pickup_location.id:
                    customer.default_pickup_location = pickup_location
                    customer.save(update_fields=['default_pickup_location'])

                for item in items:
                    OrderItem.objects.create(
                        order=order,
                        product=item.product,
                        quantity=item.quantity,
                        unit_price=item.product.price,
                    )

                # Subtract stock as soon as the order is created, independent
                # of any later status change (record_purchase_log is idempotent).
                order.record_purchase_log()

                order.status = 'in progress'
                order.save(update_fields=['status'])

                cart.items.all().delete()

            send_order_notification(order)
            request.session['customer_id'] = customer.id
            return redirect(reverse('order_success', kwargs={'order_id': order.id}))
    else:
        initial = {}
        if customer:
            initial = {'full_name': customer.full_name, 'email': customer.email}
            if customer.default_pickup_location_id:
                initial['delivery_option'] = 'pick-up'
                initial['pickup_location'] = customer.default_pickup_location_id
        form = CheckoutForm(initial=initial)

    return render(request, 'orders/checkout.html', {'form': form, 'items': items})


def order_success(request, order_id):
    order = get_object_or_404(Order, id=order_id)
    return render(request, 'orders/order_success.html', {'order': order})


def order_detail(request, order_id):
    order = get_object_or_404(Order, id=order_id)
    customer_id = request.session.get('customer_id')
    if order.customer_id and order.customer_id != customer_id:
        return redirect(reverse('product_list'))
    if request.method == 'POST':
        delivery_option = request.POST.get('delivery_option', '').strip()
        delivery_address = request.POST.get('delivery_address', '').strip()
        payment_option = request.POST.get('payment_option', '').strip()
        pickup_location = None
        if delivery_option == 'pick-up':
            pickup_location_id = request.POST.get('pickup_location', '').strip()
            if pickup_location_id:
                pickup_location = PickupLocation.objects.filter(
                    id=pickup_location_id, is_active=True
                ).first()
        order.delivery_option = delivery_option
        order.delivery_address = delivery_address if delivery_option == 'delivery' else ''
        order.pickup_location = pickup_location
        order.pickup_location_name = pickup_location.name if pickup_location else ''
        order.payment_option = payment_option
        order.save(update_fields=[
            'delivery_option', 'delivery_address', 'pickup_location',
            'pickup_location_name', 'payment_option',
        ])

        # Keep the customer's default pick-up point in sync with their edit.
        if pickup_location and order.customer_id and order.customer.default_pickup_location_id != pickup_location.id:
            order.customer.default_pickup_location = pickup_location
            order.customer.save(update_fields=['default_pickup_location'])
        return redirect(reverse('order_detail', kwargs={'order_id': order.id}))
    items = order.items.select_related('product')
    code = request.session.get('currency', 'USD')
    rate = Decimal('1.0')
    symbol = '$'
    if code != 'USD':
        record = CurrencyRate.objects.filter(code=code).first()
        if record:
            rate = record.rate
            symbol = record.symbol or symbol
        else:
            code = 'USD'

    subtotal = Decimal('0.00')
    for item in items:
        product_discount = item.product.discount if item.product else Decimal('0.00')
        line_total = item.line_total() * (Decimal('1.00') - (product_discount / Decimal('100.00')))
        line_total = (line_total * rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        subtotal += line_total
    order_discount = order.discount or Decimal('0.00')
    total = subtotal * (Decimal('1.00') - (order_discount / Decimal('100.00')))
    total = total.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return render(
        request,
        'orders/order_detail.html',
        {
            'order': order,
            'items': items,
            'total': total,
            'currency_symbol': symbol,
            'pickup_locations': PickupLocation.objects.filter(is_active=True),
        },
    )
