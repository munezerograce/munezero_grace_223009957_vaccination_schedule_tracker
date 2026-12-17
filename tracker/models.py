from django.db import models


class DemoAccount(models.Model):
    class AccountType(models.TextChoices):
        PATIENT = "patient", "Patient"
        GUARDIAN = "guardian", "Guardian"

    email = models.EmailField(unique=True)
    account_type = models.CharField(max_length=8, choices=AccountType.choices, default="", blank=True)
    uuid = models.UUIDField(unique=True)
    password = models.CharField(max_length=128)
    confirmed = models.BooleanField(default=False)
    confirmation = models.CharField(max_length=128, blank=True)
    mail_at = models.DateTimeField(null=True, blank=True)
    reset_digest = models.CharField(max_length=64, blank=True)
    reset_expires = models.DateTimeField(null=True, blank=True)
    session_version = models.PositiveIntegerField(default=0)
    administrator = models.BooleanField(default=False)
    provider_requested = models.BooleanField(default=False)
    email_reminders = models.BooleanField(default=False)


class Worker(models.Model):
    user_id = models.UUIDField(primary_key=True)
    label = models.CharField(max_length=100)
    manage_catalog = models.BooleanField(default=False)
    active = models.BooleanField(default=True)


class Child(models.Model):
    name = models.CharField(max_length=100)
    birth_date = models.DateField()
    guardian_id = models.UUIDField(db_index=True)
    sector = models.CharField(max_length=80)
    workers = models.ManyToManyField(Worker, related_name="patients", blank=True)

    class Meta:
        db_table = "children"


class GuardianShare(models.Model):
    child = models.ForeignKey(Child, on_delete=models.CASCADE)
    guardian_id = models.UUIDField(db_index=True)
    accepted = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["child", "guardian_id"], name="unique_guardian_share")]


class Vaccine(models.Model):
    name = models.CharField(max_length=100, unique=True)


class Schedule(models.Model):
    vaccine = models.ForeignKey(Vaccine, on_delete=models.PROTECT)
    number = models.PositiveSmallIntegerField()
    offset_days = models.PositiveIntegerField()
    active = models.BooleanField(default=True)
    source = models.CharField(max_length=250, blank=True)
    version = models.CharField(max_length=80, blank=True)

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
        indexes = [models.Index(fields=["child", "due_date"], name="dose_patient_planned")]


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
    clinic = models.CharField(max_length=120, blank=True)
    rescheduled = models.BooleanField(default=False)
    dose = models.ForeignKey(Dose, on_delete=models.PROTECT, null=True, blank=True)
    reminder_sent = models.BooleanField(default=False)
    status = models.CharField(max_length=12, choices=Status, default=Status.SCHEDULED)

    class Meta:
        indexes = [models.Index(fields=["child", "status", "starts_at"], name="visit_patient_status_time")]
