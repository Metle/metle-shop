"""Default email template contents.

Used as the fallback when no EmailTemplate row exists, and to seed the
editable rows via a data migration.
"""

DEFAULT_TEMPLATES = {
    'new_order': {
        'subject': 'New order {{ order.order_number }}',
        'body': (
            '<p>New order <strong>{{ order.order_number }}</strong></p>\n'
            '<p>Customer: {{ order.full_name }} ({{ order.email }})</p>\n'
            '<p>Fulfilment: {{ order.delivery_option }}'
            '{% if order.delivery_address %} &mdash; {{ order.delivery_address }}{% endif %}</p>\n'
            '<h3>Items</h3>\n'
            '<ul>{% for item in items %}'
            '<li>{{ item.product.name }} &times; {{ item.quantity }} @ {{ item.unit_price }}</li>'
            '{% endfor %}</ul>\n'
            '<p><strong>Total: {{ total }}</strong></p>'
        ),
    },
    'ready for pickup': {
        'subject': 'Your order {{ order.order_number }} is ready for pickup',
        'body': (
            '<p>Hi {{ order.full_name }},</p>\n'
            '<p>Your order <strong>{{ order.order_number }}</strong> is ready for pickup.</p>\n'
            '<p>Fulfilment: pick-up</p>\n'
            '{% if order.pickup_location_name %}'
            '<p>Pickup location: {{ order.pickup_location_name }}</p>\n'
            '{% endif %}'
            '{% if order.window_start and order.window_end %}'
            '<p>Pickup time: {{ order.window_start|date:"D j M Y, H:i" }} &ndash; {{ order.window_end|date:"H:i" }}</p>\n'
            '{% endif %}'
            '<p>Amount due:</p>\n'
            '<ul>{% for p in prices %}<li>{{ p.code }}: {{ p.symbol }}{{ p.amount }}</li>{% endfor %}</ul>\n'
            '{% if order.payment_option == "bank transfer" %}'
            '<p>Bank information: DSB (SRD = 9928812; $ = 2492679) t.n.v. Christina Ngai. '
            'Please app a receipt for bank transfers.</p>\n'
            '{% endif %}'
            '<p>Questions? Call us at +5978124809.</p>\n'
            '<p>Thank you for shopping with Utsukushi.</p>'
        ),
    },
    'delivery scheduled': {
        'subject': 'Your order {{ order.order_number }} has been scheduled for delivery',
        'body': (
            '<p>Hi {{ order.full_name }},</p>\n'
            '<p>Your order <strong>{{ order.order_number }}</strong> has been scheduled for delivery.</p>\n'
            '<p>Fulfilment: delivery</p>\n'
            '{% if order.delivery_address %}'
            '<p>Delivery address: {{ order.delivery_address }}</p>\n'
            '{% endif %}'
            '{% if order.window_start and order.window_end %}'
            '<p>Delivery time: {{ order.window_start|date:"D j M Y, H:i" }} &ndash; {{ order.window_end|date:"H:i" }}</p>\n'
            '{% endif %}'
            '<p>Amount due:</p>\n'
            '<ul>{% for p in prices %}<li>{{ p.code }}: {{ p.symbol }}{{ p.amount }}</li>{% endfor %}</ul>\n'
            '{% if order.payment_option == "bank transfer" %}'
            '<p>Bank information: DSB (SRD = 9928812; $ = 2492679) t.n.v. Christina Ngai. '
            'Please app a receipt for bank transfers.</p>\n'
            '{% endif %}'
            '<p>Questions? Call us at +5978124809.</p>\n'
            '<p>Thank you for shopping with Utsukushi.</p>'
        ),
    },
}
