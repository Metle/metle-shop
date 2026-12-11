from django.db import migrations

from orders.email_defaults import DEFAULT_TEMPLATES

# Customer-facing fulfilment emails. Re-refreshed now that they carry the
# fulfilment option, location/address, time window, dual-currency amount due,
# shop contact number and bank-transfer instructions.
CUSTOMER_KEYS = ('ready for pickup', 'delivery scheduled')


def refresh_templates(apps, schema_editor):
    EmailTemplate = apps.get_model('orders', 'EmailTemplate')
    for key in CUSTOMER_KEYS:
        data = DEFAULT_TEMPLATES[key]
        EmailTemplate.objects.update_or_create(
            key=key,
            defaults={'subject': data['subject'], 'body': data['body']},
        )


def noop(apps, schema_editor):
    # Content refresh only; nothing to undo.
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('orders', '0012_alter_emailtemplate_body'),
    ]

    operations = [
        migrations.RunPython(refresh_templates, noop),
    ]
