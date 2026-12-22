from ninja.errors import HttpError

from core.utils import iso, user_out

from .models import Meeting


def serialize(m):
    return {"id": m.id, "project_id": m.project_id, "title": m.title, "held_on": m.held_on.isoformat(),
            "body": m.body, "author": user_out(m.author), "created_at": iso(m.created_at)}


def list_meetings(pid):
    return Meeting.objects.filter(project_id=pid).select_related("author").order_by("-held_on", "-id")


def find_meeting(pid, mid):
    return Meeting.objects.select_related("author").filter(project_id=pid, id=mid).first()


def create_meeting(project, user, title, held_on, body):
    if not title.strip():
        raise HttpError(400, "Title must not be blank")
    return Meeting.objects.create(project=project, title=title, held_on=held_on, body=body, author=user)
