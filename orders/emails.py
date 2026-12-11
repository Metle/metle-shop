import logging
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template import Context, Template
from django.utils.html import strip_tags

from .email_defaults import DEFAULT_TEMPLATES

logger = logging.getLogger(__name__)


def _order_total(order):
    subtotal = Decimal('0.00')
    for item in order.items.all():
        line_total = item.line_total()
        product_discount = item.product.discount if item.product else Decimal('0.00')
        subtotal += line_total * (Decimal('1.00') - (product_discount / Decimal('100.00')))
    order_discount = order.discount or Decimal('0.00')
    total = subtotal * (Decimal('1.00') - (order_discount / Decimal('100.00')))
    return max(total, Decimal('0.00')).quantize(Decimal('0.01'))


def _render(key, context_dict):
    from .models import EmailTemplate

    defaults = DEFAULT_TEMPLATES.get(key, {'subject': '', 'body': ''})
    template = EmailTemplate.objects.filter(key=key).first()
    subject_src = template.subject if template else defaults['subject']
    body_src = template.body if template else defaults['body']
    subject = Template(subject_src).render(Context(context_dict)).strip()
    html_body = Template(body_src).render(Context(context_dict))
    return subject, html_body


def _send(key, context_dict, recipient):
    """Send one templated email. Returns True on success, False otherwise."""
    if not recipient:
        return False
    try:
        subject, html_body = _render(key, context_dict)
        message = EmailMultiAlternatives(
            subject=subject,
            body=strip_tags(html_body),
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient],
        )
        message.attach_alternative(html_body, 'text/html')
        message.send()
        return True
    except Exception:
        logger.exception("Failed to send '%s' email to %s", key, recipient)
        return False


def _price_lines(order, total_usd):
    """Build the amount-due lines shown in customer emails.

    Always includes SRD. The other currency is EUR when the customer picked
    Euro, otherwise USD (the base currency). Returns a list of
    {'code', 'symbol', 'amount'} dicts.
    """
    from store.models import CurrencyRate

    def convert(rate):
        return (total_usd * rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    # Prefer the currency snapshotted on the order; fall back to the
    # customer's current preference for orders placed before the snapshot.
    selected_currency = (order.currency or '').upper()
    if not selected_currency and order.customer_id and order.customer:
        selected_currency = (order.customer.currency or '').upper()

    lines = []
    if selected_currency == 'EUR':
        eur = CurrencyRate.objects.filter(code='EUR').first()
        if eur:
            lines.append({'code': 'EUR', 'symbol': eur.symbol or '€', 'amount': convert(eur.rate)})
    if not lines:
        lines.append({'code': 'USD', 'symbol': '$', 'amount': convert(Decimal('1'))})

    srd = CurrencyRate.objects.filter(code='SRD').first()
    if srd:
        lines.append({'code': 'SRD', 'symbol': srd.symbol or 'SR$', 'amount': convert(srd.rate)})
    return lines


def _order_context(order):
    total = _order_total(order)
    return {
        'order': order,
        'items': list(order.items.select_related('product')),
        'total': total,
        'prices': _price_lines(order, total),
    }


def send_order_notification(order):
    """Notify the shop owner that a new order was placed."""
    recipient = getattr(settings, 'ORDER_NOTIFICATION_EMAIL', '')
    _send('new_order', _order_context(order), recipient)


def send_status_update(order):
    """Email the customer when the order reaches a fulfilment status.

    Records the outcome on ``order._status_email_failed`` so callers (e.g. the
    admin) can surface a warning when delivery fails. Returns True on success.
    """
    if order.status not in ('ready for pickup', 'delivery scheduled'):
        return None
    sent = _send(order.status, _order_context(order), order.email)
    order._status_email_failed = not sent
    return sent
