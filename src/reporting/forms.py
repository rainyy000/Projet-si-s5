from datetime import timedelta

from django import forms
from django.utils import timezone

from . import adapters as ad

DATE = lambda: forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class _Base(forms.Form):
    residence = forms.ChoiceField(required=False)
    borough = forms.ChoiceField(required=False)
    unit_type = forms.ChoiceField(required=False, label="Accommodation type")

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.fields["residence"].choices = [("", "All residences")] + [(str(i), n) for i, n in ad.residence_choices()]
        self.fields["borough"].choices = [("", "All boroughs")] + [(str(i), n) for i, n in ad.borough_choices()]
        self.fields["unit_type"].choices = [("", "All types")] + [(str(i), n) for i, n in ad.unit_type_choices()]
        for f in self.fields.values():
            f.widget.attrs["class"] = "form-select" if isinstance(f.widget, forms.Select) else "form-control"

    def ids(self):
        cd = self.cleaned_data
        to_int = lambda v: int(v) if v else None
        return to_int(cd.get("residence")), to_int(cd.get("borough")), to_int(cd.get("unit_type"))


class OccupancyForm(_Base):
    on_date = forms.DateField(widget=DATE(), label="Snapshot date")
    from_date = forms.DateField(widget=DATE(), label="Trend from")
    to_date = forms.DateField(widget=DATE(), label="Trend to")
    group_by = forms.ChoiceField(choices=[("residence", "By residence"), ("type", "By accommodation type"), ("borough", "By borough")], label="Group by")

    def clean(self):
        cd = super().clean()
        a, b = cd.get("from_date"), cd.get("to_date")
        if a and b:
            if a > b:
                raise forms.ValidationError("'Trend from' must not be after 'Trend to'.")
            if (b.year - a.year) * 12 + b.month - a.month > 36:
                raise forms.ValidationError("Please choose a trend period of at most 36 months.")
        return cd


class ApplicationsForm(_Base):
    date_from = forms.DateField(widget=DATE(), label="Submitted from")
    date_to = forms.DateField(widget=DATE(), label="Submitted to")
    rank = forms.ChoiceField(choices=[("1", "Primary choice only"), ("all", "Every ranked choice")], label="Distribution counts")

    def clean(self):
        cd = super().clean()
        if cd.get("date_from") and cd.get("date_to") and cd["date_from"] > cd["date_to"]:
            raise forms.ValidationError("'Submitted from' must not be after 'Submitted to'.")
        return cd


def occupancy_defaults(today=None):
    t = today or timezone.localdate()
    m0 = (t.replace(day=1) - timedelta(days=150)).replace(day=1)
    return {"on_date": t.isoformat(), "from_date": m0.isoformat(), "to_date": (t + timedelta(days=90)).isoformat(), "group_by": "residence"}


def applications_defaults(today=None):
    t = today or timezone.localdate()
    return {"date_from": (t - timedelta(days=365)).isoformat(), "date_to": t.isoformat(), "rank": "1"}
