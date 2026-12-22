from django.conf import settings
from django.db import models


class Project(models.Model):
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Membership(models.Model):
    ROLES = [("member", "member"), ("manager", "manager")]
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=20, choices=ROLES, default="member")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "user"], name="uniq_project_user")]
