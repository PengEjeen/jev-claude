from django.db import models


class Activity(models.Model):
    project = models.ForeignKey("core.Project", on_delete=models.CASCADE, related_name="activities")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    start_date = models.DateField()
    end_date = models.DateField()
    progress = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "code"], name="uniq_activity_code")]
