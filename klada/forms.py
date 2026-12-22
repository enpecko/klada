from datetime import timedelta

from django import forms
from django.conf import settings
from django.utils import timezone

from .models import CompetitionSettings


class OrisSyncRequestForm(forms.Form):
    date_from = forms.DateField(
        label="Od data",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    date_to = forms.DateField(
        label="Do data",
        widget=forms.DateInput(attrs={"type": "date"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields["date_from"].initial = today - timedelta(
            days=settings.ORIS_AUTO_SYNC_PAST_DAYS
        )
        self.fields["date_to"].initial = today + timedelta(
            days=settings.ORIS_AUTO_SYNC_FUTURE_DAYS
        )

    def clean(self):
        cleaned_data = super().clean()
        date_from = cleaned_data.get("date_from")
        date_to = cleaned_data.get("date_to")
        if date_from and date_to and date_from > date_to:
            raise forms.ValidationError("Začátek období musí být před koncem nebo stejný.")
        return cleaned_data


class PlayerOrisResultsRequestForm(forms.Form):
    date_from = forms.DateField(
        label="Od data",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    date_to = forms.DateField(
        label="Do data",
        widget=forms.DateInput(attrs={"type": "date"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        settings_row = CompetitionSettings.objects.first()
        start_year = settings_row.start_year if settings_row else today.year
        self.fields["date_from"].initial = today.replace(
            year=min(start_year, today.year), month=1, day=1
        )
        self.fields["date_to"].initial = today

    def clean(self):
        cleaned_data = super().clean()
        date_from = cleaned_data.get("date_from")
        date_to = cleaned_data.get("date_to")
        if date_from and date_to and date_from > date_to:
            raise forms.ValidationError("Začátek období musí být před koncem nebo stejný.")
        return cleaned_data
