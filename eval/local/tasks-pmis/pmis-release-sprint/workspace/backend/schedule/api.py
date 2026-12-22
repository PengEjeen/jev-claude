from datetime import date
from typing import Optional

from ninja import Router, Schema
from ninja.errors import HttpError
from pydantic import Field

from core.access import get_project_or_404

from . import services

router = Router()


class ActivityIn(Schema):
    code: str = Field(max_length=30)
    name: str = Field(max_length=200)
    start_date: date
    end_date: date
    progress: int = Field(0, ge=0, le=100)


class ActivityPatch(Schema):
    name: Optional[str] = Field(None, max_length=200)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    progress: Optional[int] = Field(None, ge=0, le=100)


def _get(request, pid, aid):
    get_project_or_404(request, pid)
    a = services.find_activity(pid, aid)
    if a is None:
        raise HttpError(404, "Not found")
    return a


@router.get("/projects/{pid}/activities", response=list)
def list_activities(request, pid: int):
    get_project_or_404(request, pid)
    return [services.serialize(a) for a in services.list_activities(pid)]


@router.post("/projects/{pid}/activities", response={201: dict})
def create_activity(request, pid: int, data: ActivityIn):
    project = get_project_or_404(request, pid)
    return 201, services.serialize(services.create_activity(project, **data.dict()))


@router.get("/projects/{pid}/activities/{int:aid}", response=dict)
def get_activity(request, pid: int, aid: int):
    return services.serialize(_get(request, pid, aid))


@router.patch("/projects/{pid}/activities/{int:aid}", response=dict)
def update_activity(request, pid: int, aid: int, data: ActivityPatch):
    a = _get(request, pid, aid)
    changes = {k: v for k, v in data.dict(exclude_unset=True).items() if v is not None}
    return services.serialize(services.update_activity(a, changes))
