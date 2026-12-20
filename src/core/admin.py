from django.contrib import admin
from .models import (
    Residence,
    Building,
    Floor,
    Flat,
    AccommodationType,
    AccommodationUnit,
    AccommodationPhoto,
    Facility,
    SharedFacility,
    Rate,
    UnitStatusHistory,
    UnavailabilityPeriod,
)
admin.site.register(Residence)
admin.site.register(Building)
admin.site.register(Floor)
admin.site.register(Flat)
admin.site.register(AccommodationType)
admin.site.register(AccommodationUnit)
admin.site.register(AccommodationPhoto)
admin.site.register(Facility)
admin.site.register(SharedFacility)
admin.site.register(Rate)
admin.site.register(UnitStatusHistory)
admin.site.register(UnavailabilityPeriod)
