from .models import Membership
from .utils import user_out


def projects_of(user):
    ms = Membership.objects.filter(user=user).select_related("project").order_by("project_id")
    return [{"id": m.project_id, "name": m.project.name, "role": m.role} for m in ms]


def members_of(project_id):
    ms = Membership.objects.filter(project_id=project_id).select_related("user").order_by("user__username")
    return [{**user_out(m.user), "role": m.role} for m in ms]
