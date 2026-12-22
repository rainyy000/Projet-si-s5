import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


def new_request_number():
    return "MR-" + uuid.uuid4().hex[:8].upper()


class IncidentCategory(models.Model):
    label = models.CharField(max_length=100, unique=True)
    target_response_hours = models.PositiveIntegerField()

    def __str__(self):
        return self.label


class MaintenanceRequest(models.Model):
    URGENCY = [("LOW", "Low"), ("MEDIUM", "Medium"), ("HIGH", "High")]
    STATUS = [
        ("NEW", "New"),
        ("TO_ASSESS", "To be assessed"),
        ("SCHEDULED", "Scheduled"),
        ("IN_PROGRESS", "In progress"),
        ("AWAITING", "Awaiting provider or part"),
        ("RESOLVED", "Resolved"),
        ("CLOSED", "Closed"),
        ("REJECTED", "Rejected"),
    ]

    number = models.CharField(max_length=11, unique=True, default=new_request_number, editable=False)
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    residence = models.ForeignKey("core.Residence", on_delete=models.PROTECT)
    unit = models.ForeignKey("core.AccommodationUnit", on_delete=models.PROTECT, blank=True, null=True)
    facility = models.ForeignKey("core.SharedFacility", on_delete=models.PROTECT, blank=True, null=True)
    category = models.ForeignKey(IncidentCategory, on_delete=models.PROTECT)
    description = models.TextField()
    urgency = models.CharField(max_length=10, choices=URGENCY, default="MEDIUM")
    status = models.CharField(max_length=20, choices=STATUS, default="NEW")
    photo = models.ImageField(upload_to="maintenance_photos/", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(blank=True, null=True)

    def clean(self):
        if bool(self.unit_id) == bool(self.facility_id):
            raise ValidationError("Choose either a room or a shared area.")
        if self.unit_id and self.unit.floor.building.residence_id != self.residence_id:
            raise ValidationError("This room is not in the selected residence.")
        if self.facility_id and self.facility.residence_id != self.residence_id:
            raise ValidationError("This shared area is not in the selected residence.")

    def __str__(self):
        return self.number