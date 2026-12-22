from django.conf import settings
from django.db import models


class Meeting(models.Model):
    project = models.ForeignKey("core.Project", on_delete=models.CASCADE, related_name="meetings")
    title = models.CharField(max_length=200)
    held_on = models.DateField()
    body = models.TextField(blank=True, default="")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="meetings")
    created_at = models.DateTimeField(auto_now_add=True)
