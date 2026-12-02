from django.db import models

from .constants import PERIOD_LABELS, PERIODS


class Region(models.Model):
    """A Met Office climate region, e.g. 'UK' or 'East_Anglia'."""

    slug = models.CharField(max_length=64, unique=True, help_text="Name used in the Met Office URL")
    name = models.CharField(max_length=100)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]

    def __str__(self):
        return self.name


class Parameter(models.Model):
    """A measured climate variable, e.g. 'Tmax' (°C) or 'Rainfall' (mm)."""

    code = models.CharField(max_length=32, unique=True, help_text="Code used in the Met Office URL")
    name = models.CharField(max_length=100)
    unit = models.CharField(max_length=16)
    description = models.CharField(max_length=255, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "code"]

    def __str__(self):
        return f"{self.name} ({self.unit})"


class ClimateRecord(models.Model):
    """
    One value of one parameter, for one region, year and period.

    Stored in "long" format (one row per value) rather than one column per
    month, which keeps filtering ("July Tmax in Scotland since 1990") and
    charting simple, and lets new periods be added without schema changes.
    """

    PERIOD_CHOICES = [(p, PERIOD_LABELS[p]) for p in PERIODS]

    region = models.ForeignKey(Region, on_delete=models.CASCADE, related_name="records")
    parameter = models.ForeignKey(Parameter, on_delete=models.CASCADE, related_name="records")
    year = models.PositiveSmallIntegerField()
    period = models.CharField(max_length=3, choices=PERIOD_CHOICES)
    value = models.FloatField(null=True, blank=True, help_text="Empty when the Met Office has no value yet")

    class Meta:
        ordering = ["region", "parameter", "year", "period"]
        constraints = [
            models.UniqueConstraint(
                fields=["region", "parameter", "year", "period"], name="unique_climate_record"
            )
        ]
        indexes = [
            models.Index(fields=["region", "parameter", "period", "year"]),
            models.Index(fields=["parameter", "period", "year"]),
        ]

    def __str__(self):
        return f"{self.region.slug} {self.parameter.code} {self.year} {self.period}: {self.value}"


class IngestionLog(models.Model):
    """Audit trail of every attempt to download and store a Met Office file."""

    STATUS_SUCCESS = "success"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [(STATUS_SUCCESS, "Success"), (STATUS_FAILED, "Failed")]

    region = models.ForeignKey(Region, on_delete=models.CASCADE, related_name="ingestions")
    parameter = models.ForeignKey(Parameter, on_delete=models.CASCADE, related_name="ingestions")
    source_url = models.URLField(max_length=500)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES)
    rows_saved = models.PositiveIntegerField(default=0)
    source_last_updated = models.CharField(
        max_length=64, blank=True, help_text="'Last updated' text from the file header"
    )
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.region.slug}/{self.parameter.code} {self.status} at {self.created_at:%Y-%m-%d %H:%M}"
