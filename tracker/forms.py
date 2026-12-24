from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import CURRENCIES, E164


class RegisterForm(UserCreationForm):
    phone_number = forms.CharField(max_length=16, validators=[E164], help_text="e.g. +255712345678")
    default_currency = forms.ChoiceField(choices=CURRENCIES)

    def save(self, commit=True):
        user = super().save(commit)
        profile = user.profile
        profile.phone_number = self.cleaned_data["phone_number"]
        profile.default_currency = self.cleaned_data["default_currency"]
        profile.save()
        return user
