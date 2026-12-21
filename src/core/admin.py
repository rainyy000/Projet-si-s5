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

class ResidenceAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'city', 'borough', 'status')
    search_fields = ('name', 'code', 'city', 'borough', 'postcode')
    list_filter = ('status', 'city', 'borough')

class BuildingAdmin(admin.ModelAdmin):
    list_display = ('name', 'residence', 'description')
    search_fields = ('name','residence__name')
    list_filter = ('residence',)

class FloorAdmin(admin.ModelAdmin):
    list_display = ('number', 'building', 'description')
    search_fields = ('building__name',)
    list_filter = ('building',)

class FlatAdmin(admin.ModelAdmin):
    list_display = ('number', 'floor', 'description')
    search_fields = ('floor__building__name', 'number')
    list_filter = ('floor',)

class AccommodationUnitAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'floor', 'accommodation_type', 'status', 'available_from')
    search_fields = ('name', 'code', 'floor__building__name', 'floor__number', 'accommodation_type__name')
    list_filter = ('status', 'accommodation_type')

class AccommodationTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'capacity', 'indicative_area', 'private_bathroom', 'furnished', 'accessible')
    search_fields = ('name',)
    list_filter = ('private_bathroom', 'furnished', 'accessible')

class AccommodationPhotoAdmin(admin.ModelAdmin):
    list_display = ('accommodation_unit', 'photo', 'description')
    search_fields = ('accommodation_unit__name', 'accommodation_unit__code')
    list_filter = ('accommodation_unit',)

class FacilityAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'description')
    search_fields = ('name',)
    list_filter = ('category',)

class SharedFacilityAdmin(admin.ModelAdmin):
    list_display = ('name', 'residence', 'description')
    search_fields = ('name', 'residence__name')
    list_filter = ('residence',)

class RateAdmin(admin.ModelAdmin):
    list_display = ('residence', 'accommodation_type', 'amount', 'period', 'start_date', 'end_date')
    search_fields = ('residence__name', 'accommodation_type__name')
    list_filter = ('residence', 'accommodation_type', 'period')

class UnitStatusHistoryAdmin(admin.ModelAdmin):
    list_display = ('accommodation_unit', 'status', 'start_date', 'end_date')
    search_fields = ('accommodation_unit__name', 'accommodation_unit__code')
    list_filter = ('status',)

class UnavailabilityPeriodAdmin(admin.ModelAdmin):
    list_display = ('accommodation_unit', 'start_date', 'end_date', 'reason')
    search_fields = ('accommodation_unit__name', 'accommodation_unit__code')
    list_filter = ('accommodation_unit',)
      
admin.site.register(Residence, ResidenceAdmin)
admin.site.register(Building, BuildingAdmin)
admin.site.register(Floor, FloorAdmin)
admin.site.register(Flat, FlatAdmin)
admin.site.register(AccommodationType, AccommodationTypeAdmin)
admin.site.register(AccommodationUnit, AccommodationUnitAdmin)
admin.site.register(AccommodationPhoto, AccommodationPhotoAdmin)
admin.site.register(Facility, FacilityAdmin)
admin.site.register(SharedFacility, SharedFacilityAdmin)
admin.site.register(Rate, RateAdmin)
admin.site.register(UnitStatusHistory, UnitStatusHistoryAdmin)
admin.site.register(UnavailabilityPeriod, UnavailabilityPeriodAdmin)
