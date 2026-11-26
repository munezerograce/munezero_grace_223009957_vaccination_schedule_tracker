from django.db import models


class DemoAccount(models.Model):
    email = models.EmailField(unique=True)
    uuid = models.UUIDField(unique=True)
    password = models.CharField(max_length=128)
    confirmed = models.BooleanField(default=False)
    confirmation = models.CharField(max_length=128, blank=True)


class Worker(models.Model):
    user_id = models.UUIDField(primary_key=True)
    label = models.CharField(max_length=100)
    manage_catalog = models.BooleanField(default=False)


class Child(models.Model):
    name = models.CharField(max_length=100)
    birth_date = models.DateField()
    guardian_id = models.UUIDField(db_index=True)
    sector = models.CharField(max_length=80)
    workers = models.ManyToManyField(Worker, related_name="patients", blank=True)

    class Meta:
        db_table = "children"


class Vaccine(models.Model):
    name = models.CharField(max_length=100, unique=True)


class Schedule(models.Model):
    vaccine = models.ForeignKey(Vaccine, on_delete=models.PROTECT)
    number = models.PositiveSmallIntegerField()
    offset_days = models.PositiveIntegerField()
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["vaccine", "number"], name="unique_schedule_dose")]


class Dose(models.Model):
    child = models.ForeignKey(Child, on_delete=models.PROTECT, related_name="doses")
    schedule = models.ForeignKey(Schedule, on_delete=models.PROTECT)
    due_date = models.DateField()
    given_date = models.DateField(null=True, blank=True)
    worker = models.ForeignKey(Worker, on_delete=models.PROTECT, null=True)

    class Meta:
        db_table = "doses"
        constraints = [models.UniqueConstraint(fields=["child", "schedule"], name="unique_patient_dose")]


class Correction(models.Model):
    dose = models.ForeignKey(Dose, on_delete=models.PROTECT, related_name="corrections")
    worker = models.ForeignKey(Worker, on_delete=models.PROTECT)
    previous_date = models.DateField()
    revised_date = models.DateField()
    reason = models.CharField(max_length=250)
    recorded_at = models.DateTimeField(auto_now_add=True)


class Appointment(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        ATTENDED = "attended", "Attended"
        CANCELLED = "cancelled", "Cancelled"

    child = models.ForeignKey(Child, on_delete=models.PROTECT, related_name="appointments")
    worker = models.ForeignKey(Worker, on_delete=models.PROTECT)
    starts_at = models.DateTimeField()
    status = models.CharField(max_length=12, choices=Status, default=Status.SCHEDULED)
