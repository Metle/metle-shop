from django import forms

from .models import PickupLocation


class CheckoutForm(forms.Form):
    DELIVERY_CHOICES = [
        ('pick-up', 'Pick-up'),
        ('delivery', 'Delivery'),
    ]

    PAYMENT_CHOICES = [
        ('cash', 'Cash'),
        ('bank transfer', 'Bank transfer'),
    ]

    full_name = forms.CharField(max_length=200)
    email = forms.EmailField()
    delivery_option = forms.ChoiceField(choices=DELIVERY_CHOICES)
    pickup_location = forms.ModelChoiceField(
        queryset=PickupLocation.objects.none(),
        widget=forms.RadioSelect,
        required=False,
        empty_label=None,
    )
    delivery_address = forms.CharField(required=False, widget=forms.Textarea)
    payment_option = forms.ChoiceField(choices=PAYMENT_CHOICES)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['pickup_location'].queryset = PickupLocation.objects.filter(is_active=True)

    def clean(self):
        cleaned_data = super().clean()
        delivery_option = cleaned_data.get('delivery_option')
        if delivery_option == 'delivery' and not (cleaned_data.get('delivery_address') or '').strip():
            self.add_error('delivery_address', 'An address is required for delivery.')
        if delivery_option == 'pick-up' and not cleaned_data.get('pickup_location'):
            self.add_error('pickup_location', 'Please choose a pick-up location.')
        return cleaned_data
