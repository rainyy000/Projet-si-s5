from django import forms
from .models import AccommodationUnit

class AccommodationUnitForm(forms.ModelForm):
    class Meta:
        model = AccommodationUnit
        fields = '__all__'
        