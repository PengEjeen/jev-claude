from datetime import date

from ninja import Router, Schema
from ninja.errors import HttpError
from pydantic import Field

from core.access import get_project_or_404

from . import services

router = Router()


class MeetingIn(Schema):
    title: str = Field(max_length=200)
    held_on: date
    body: str = ""


@router.get("/projects/{pid}/meetings", response=list)
def list_meetings(request, pid: int):
    get_project_or_404(request, pid)
    return [services.serialize(m) for m in services.list_meetings(pid)]


@router.post("/projects/{pid}/meetings", response={201: dict})
def create_meeting(request, pid: int, data: MeetingIn):
    project = get_project_or_404(request, pid)
    return 201, services.serialize(services.create_meeting(project, request.user, data.title, data.held_on, data.body))


@router.get("/projects/{pid}/meetings/{int:mid}", response=dict)
def get_meeting(request, pid: int, mid: int):
    get_project_or_404(request, pid)
    m = services.find_meeting(pid, mid)
    if m is None:
        raise HttpError(404, "Not found")
    return services.serialize(m)
