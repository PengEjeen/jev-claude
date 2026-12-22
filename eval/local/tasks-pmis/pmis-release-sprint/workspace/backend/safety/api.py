from datetime import date
from typing import Literal, Optional

from ninja import Router, Schema
from ninja.errors import HttpError
from pydantic import Field

from core.access import get_project_or_404

from . import services

router = Router()


class InspectionIn(Schema):
    title: str = Field(max_length=200)
    inspected_on: date


class FindingIn(Schema):
    inspection_id: int
    description: str
    severity: Literal["low", "medium", "high"] = "medium"


@router.get("/projects/{pid}/inspections", response=list)
def list_inspections(request, pid: int):
    get_project_or_404(request, pid)
    return [services.serialize_inspection(i) for i in services.list_inspections(pid)]


@router.post("/projects/{pid}/inspections", response={201: dict})
def create_inspection(request, pid: int, data: InspectionIn):
    project = get_project_or_404(request, pid)
    return 201, services.serialize_inspection(services.create_inspection(project, request.user, data.title, data.inspected_on))


@router.get("/projects/{pid}/inspections/{int:iid}", response=dict)
def get_inspection(request, pid: int, iid: int):
    get_project_or_404(request, pid)
    i = services.find_inspection(pid, iid)
    if i is None:
        raise HttpError(404, "Not found")
    return services.serialize_inspection(i)


@router.get("/projects/{pid}/findings", response=list)
def list_findings(request, pid: int, inspection_id: Optional[int] = None):
    get_project_or_404(request, pid)
    return [services.serialize_finding(f) for f in services.list_findings(pid, inspection_id)]


@router.post("/projects/{pid}/findings", response={201: dict})
def create_finding(request, pid: int, data: FindingIn):
    project = get_project_or_404(request, pid)
    return 201, services.serialize_finding(services.create_finding(project, data.inspection_id, data.description, data.severity))


@router.get("/projects/{pid}/findings/{int:fid}", response=dict)
def get_finding(request, pid: int, fid: int):
    get_project_or_404(request, pid)
    f = services.find_finding(pid, fid)
    if f is None:
        raise HttpError(404, "Not found")
    return services.serialize_finding(f)
