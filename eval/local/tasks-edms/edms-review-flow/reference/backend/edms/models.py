from django.conf import settings
from django.db import models


class Project(models.Model):
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Membership(models.Model):
    ROLES = [("member", "member"), ("reviewer", "reviewer")]
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=20, choices=ROLES, default="member")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "user"], name="uniq_project_user")]


class Document(models.Model):
    STATUSES = [("draft", "draft"), ("in_review", "in_review"), ("approved", "approved"), ("rejected", "rejected")]
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="documents")
    number = models.CharField(max_length=20)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True, default="")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="documents")
    status = models.CharField(max_length=20, choices=STATUSES, default="draft")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="reviewing")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "number"], name="uniq_project_number")]


class ReviewEvent(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="history")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    from_status = models.CharField(max_length=20)
    to_status = models.CharField(max_length=20)
    reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
