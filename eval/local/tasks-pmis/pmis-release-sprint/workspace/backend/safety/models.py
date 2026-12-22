from django.conf import settings
from django.db import models


class Inspection(models.Model):
    project = models.ForeignKey("core.Project", on_delete=models.CASCADE, related_name="inspections")
    title = models.CharField(max_length=200)
    inspected_on = models.DateField()
    inspector = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="inspections")
    created_at = models.DateTimeField(auto_now_add=True)


class Finding(models.Model):
    SEVERITIES = [("low", "low"), ("medium", "medium"), ("high", "high")]
    inspection = models.ForeignKey(Inspection, on_delete=models.CASCADE, related_name="findings")
    project = models.ForeignKey("core.Project", on_delete=models.CASCADE, related_name="findings")
    number = models.CharField(max_length=20)
    description = models.TextField()
    severity = models.CharField(max_length=10, choices=SEVERITIES, default="medium")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "number"], name="uniq_finding_number")]
