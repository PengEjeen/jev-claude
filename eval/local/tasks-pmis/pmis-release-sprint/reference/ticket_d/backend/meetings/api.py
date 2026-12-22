from datetime import date

from ninja import Body, Router, Schema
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


# Weekly routes are declared before the {int:mid} ones. Query params are read from request.GET and follow-up
# bodies arrive as raw dicts, so the 404 checks run before any 400 (Ninja would validate declared params first).
@router.get("/projects/{pid}/meetings/weekly", response=dict)
def weekly(request, pid: int):
    get_project_or_404(request, pid)
    start, end = services.parse_week(request.GET)
    return services.weekly_summary(pid, start, end)


@router.get("/projects/{pid}/meetings/weekly/export")
def weekly_export(request, pid: int):
    get_project_or_404(request, pid)
    start, end = services.parse_week(request.GET)
    return services.weekly_csv(pid, start, end)


@router.get("/projects/{pid}/meetings/{int:mid}", response=dict)
def get_meeting(request, pid: int, mid: int):
    get_project_or_404(request, pid)
    m = services.find_meeting(pid, mid)
    if m is None:
        raise HttpError(404, "Not found")
    return services.serialize(m)


@router.post("/projects/{pid}/meetings/{int:mid}/followups", response={201: dict})
def create_followup(request, pid: int, mid: int, data: dict = Body(...)):
    get_project_or_404(request, pid)
    m = services.find_meeting(pid, mid)
    if m is None:
        raise HttpError(404, "Not found")
    f = services.create_followup(m, services.clean_followup(pid, data, partial=False))
    return 201, services.serialize_followup(services.find_followup(pid, f.id))


@router.get("/projects/{pid}/meetings/{int:mid}/followups", response=list)
def list_meeting_followups(request, pid: int, mid: int):
    get_project_or_404(request, pid)
    if services.find_meeting(pid, mid) is None:
        raise HttpError(404, "Not found")
    return [services.serialize_followup(f) for f in services.list_for_meeting(pid, mid)]


@router.get("/projects/{pid}/followups", response=list)
def list_followups(request, pid: int):
    get_project_or_404(request, pid)
    return [services.serialize_followup(f, with_meeting=True) for f in services.list_for_project(pid, request.GET)]


@router.patch("/projects/{pid}/followups/{int:fid}", response=dict)
def update_followup(request, pid: int, fid: int, data: dict = Body(...)):
    get_project_or_404(request, pid)
    f = services.find_followup(pid, fid)
    if f is None:
        raise HttpError(404, "Not found")
    return services.serialize_followup(services.update_followup(f, services.clean_followup(pid, data, partial=True)))
