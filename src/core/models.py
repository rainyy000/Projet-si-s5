from django.db import models

class Residence(models.Model):
    name = models.CharField(max_length=100)
    address = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    city = models.CharField(max_length=100)
    code=models.CharField(max_length=20, unique=True)
    borough = models.CharField(max_length=100)
    postcode = models.CharField(max_length=20)
    telephone = models.CharField(max_length=20)
    email = models.EmailField()
    manager = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=30)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, blank=True, null=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, blank=True, null=True)
    def __str__(self):
        return self.name


class Building(models.Model):
    residence = models.ForeignKey(Residence, on_delete=models.CASCADE, related_name='buildings')
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    def __str__(self):
        return self.name

class Floor(models.Model):
    building = models.ForeignKey(Building, on_delete=models.CASCADE, related_name='floors')
    number = models.IntegerField()
    description = models.TextField(blank=True)
    def __str__(self):
        return f"Floor {self.number}"

class Flat(models.Model):
    floor = models.ForeignKey(Floor, on_delete=models.CASCADE, related_name='flats')
    number = models.CharField(max_length=10)
    description = models.TextField(blank=True)
    def __str__(self):
        return f"Flat {self.number}"

class AccommodationType(models.Model):
    name = models.CharField(max_length=100, choices=[
            ('SINGLE_ROOM', 'Single room'),
            ('EN_SUITE', 'En-suite'),
            ('STUDIO', 'Studio'),
            ('SHARED_FLAT', 'Shared flat'),
        ])
    description = models.TextField(blank=True)
    capacity = models.PositiveIntegerField()
    indicative_area = models.DecimalField(max_digits=10, decimal_places=2)
    private_bathroom = models.BooleanField(default=False)
    furnished = models.BooleanField(default=False)
    accessible = models.BooleanField(default=False)
    def __str__(self):
        return self.name


class AccommodationUnit(models.Model):
    floor = models.ForeignKey(Floor, on_delete=models.CASCADE, related_name='accommodation_units')
    flat = models.ForeignKey(Flat, on_delete=models.CASCADE, related_name='accommodation_units', blank=True, null=True)
    name = models.CharField(max_length=100)
    capacity = models.PositiveIntegerField()
    accommodation_type = models.ForeignKey(AccommodationType, on_delete=models.CASCADE, related_name='accommodation_units')
    area = models.DecimalField(max_digits=10, decimal_places=2)
    private_bathroom = models.BooleanField(default=False)
    furnished = models.BooleanField(default=False)
    accessible = models.BooleanField(default=False)
    description = models.TextField(blank=True)
    code = models.CharField(max_length=20, unique=True)
    status = models.CharField(
    max_length=30,
    choices=[
        ('AVAILABLE', 'Available'),
        ('RESERVED', 'Temporarily reserved'),
        ('OCCUPIED', 'Occupied'),
        ('PREPARING', 'Being prepared'),
        ('MAINTENANCE', 'Under maintenance'),
        ('UNAVAILABLE', 'Unavailable'),
    ],
    default='AVAILABLE'
     )
    available_from = models.DateField(blank=True, null=True)
    def __str__(self):
        return self.name

class AccommodationPhoto(models.Model):
    accommodation_unit = models.ForeignKey(AccommodationUnit, on_delete=models.CASCADE, related_name='photos')
    photo = models.ImageField(upload_to='accommodation_photos/')
    description = models.TextField(blank=True)

    def __str__(self):
        return f"Photo for {self.accommodation_unit.name}"

class Facility(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=50, choices=[('FACILITY', 'Facility'),
        ('SERVICE', 'Service'),
    ])
    accommodation_units = models.ManyToManyField(AccommodationUnit, related_name='facilities', blank=True)
    accommodation_types = models.ManyToManyField(AccommodationType, related_name='facilities', blank=True)

    def __str__(self):
        return self.name

class SharedFacility(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    residence = models.ForeignKey(Residence, on_delete=models.CASCADE, related_name='shared_facilities')

    def __str__(self):
        return self.name

class Rate(models.Model):
    residence = models.ForeignKey(Residence, on_delete=models.CASCADE, related_name='rates')
    accommodation_type = models.ForeignKey(AccommodationType, on_delete=models.CASCADE, related_name='rates')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    period = models.CharField(max_length=20, choices=[
    ('WEEKLY', 'Weekly'),
    ('MONTHLY', 'Monthly'),
    ('DEFINED', 'Defined period'),
])
    start_date = models.DateField()
    end_date = models.DateField(blank=True, null=True)
    bills_included = models.BooleanField(default=False)
    included_bills = models.TextField(blank=True)
    discount_percentage = models.DecimalField(max_digits=5, decimal_places=2, blank=True, null=True)
    discount_conditions = models.TextField(blank=True)
    def __str__(self):
        return f"{self.accommodation_type.name} - {self.amount} ({self.period}) from {self.start_date} to {self.end_date if self.end_date else 'present'}"

class UnitStatusHistory(models.Model):
    accommodation_unit = models.ForeignKey(AccommodationUnit, on_delete=models.CASCADE, related_name='status_history')
    status = models.CharField(
        max_length=30,
        choices=[
            ('AVAILABLE', 'Available'),
            ('RESERVED', 'Temporarily reserved'),
            ('OCCUPIED', 'Occupied'),
            ('PREPARING', 'Being prepared'),
            ('MAINTENANCE', 'Under maintenance'),
            ('UNAVAILABLE', 'Unavailable'),
        ]
    )
    start_date = models.DateField()
    end_date = models.DateField(blank=True, null=True)
    def __str__(self):
        return f"{self.accommodation_unit.name} - {self.status} from {self.start_date} to {self.end_date if self.end_date else 'present'}"

class UnavailabilityPeriod(models.Model):
    accommodation_unit = models.ForeignKey(AccommodationUnit, on_delete=models.CASCADE, related_name='unavailability_periods')
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.TextField(blank=True)
    def __str__(self):
        return f"Unavailability from {self.start_date} to {self.end_date} for {self.accommodation_unit.name}"