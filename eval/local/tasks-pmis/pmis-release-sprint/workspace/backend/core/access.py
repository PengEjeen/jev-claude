from ninja.errors import HttpError

from .models import Membership


def get_membership(request, pid):
    m = Membership.objects.filter(project_id=pid, user=request.user).select_related("project").first()
    if m is None:
        raise HttpError(404, "Not found")
    return m


def get_project_or_404(request, pid):
    """The project when the caller is a member, else 404 (unknown ids look the same)."""
    return get_membership(request, pid).project


def require_manager(request, pid):
    """The caller's membership when they manage the project; 403 for plain members, 404 for outsiders."""
    m = get_membership(request, pid)
    if m.role != "manager":
        raise HttpError(403, "Manager role required")
    return m
