from django.conf import settings
from django.db import models


class Document(models.Model):
    project = models.ForeignKey("core.Project", on_delete=models.CASCADE, related_name="documents")
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True, default="")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="documents")
    file = models.FileField(upload_to="documents/%Y/%m")
    original_name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "number"], name="uniq_document_number")]
