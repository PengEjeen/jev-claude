from datetime import date
from typing import Optional

from ninja import File, Router, Schema, UploadedFile
from ninja.errors import HttpError
from pydantic import Field

from core.access import get_project_or_404, require_manager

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


def _upload(file):
    if file is None:
        raise HttpError(400, "Multipart field 'file' is required")
    return file.read()


@router.post("/projects/{pid}/activities/import/preview", response=dict)
def preview_import(request, pid: int, file: UploadedFile = File(None)):
    require_manager(request, pid)
    rows = services.preview_import(pid, _upload(file))
    summary = {k: sum(r["action"] == k for r in rows) for k in ("create", "update", "error")}
    return {"rows": rows, "summary": summary}


@router.post("/projects/{pid}/activities/import", response={200: dict, 400: dict})
def import_activities(request, pid: int, file: UploadedFile = File(None)):
    project = require_manager(request, pid).project
    counts, rows = services.import_activities(project, _upload(file))
    if counts is None:
        return 400, {"detail": "Import has errors", "rows": rows}
    return counts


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
