from datetime import date
from typing import Any, Literal, Optional

from ninja import Router, Schema
from ninja.errors import HttpError
from pydantic import Field

from core.access import get_membership, get_project_or_404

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


# ---- corrective actions ----
class ActionIn(Schema):  # loosely typed: field problems are 400 from the service, after the 404/403 checks
    assignee_id: Any = None
    due_date: Any = None


class StatusIn(Schema):
    status: Any = None
    note: Any = None


def _finding_or_404(pid, fid):
    f = services.find_finding(pid, fid)
    if f is None:
        raise HttpError(404, "Not found")
    return f


@router.put("/projects/{pid}/findings/{int:fid}/action", response=dict)
def put_action(request, pid: int, fid: int, data: ActionIn):
    m = get_membership(request, pid)
    finding = _finding_or_404(pid, fid)
    if m.role != "manager":
        raise HttpError(403, "Manager role required")
    return services.serialize_action(services.put_action(m.project, finding, request.user, data.assignee_id, data.due_date))


@router.post("/projects/{pid}/findings/{int:fid}/action/status", response=dict)
def action_status(request, pid: int, fid: int, data: StatusIn):
    m = get_membership(request, pid)
    _finding_or_404(pid, fid)
    action = services.find_action(pid, fid)
    if action is None:
        raise HttpError(404, "Not found")
    services.change_status(action.id, request.user, m.role == "manager", data.status, data.note)
    return services.serialize_action(services.find_action(pid, fid))


@router.get("/projects/{pid}/findings/{int:fid}/action/history", response=list)
def action_history(request, pid: int, fid: int):
    get_project_or_404(request, pid)
    _finding_or_404(pid, fid)
    action = services.find_action(pid, fid)
    return services.list_history(action) if action else []


@router.get("/projects/{pid}/corrective-actions", response=list)
def list_actions(request, pid: int, status: Optional[str] = None, assignee_id: Optional[str] = None,
                 overdue: Optional[str] = None, q: Optional[str] = None):
    get_project_or_404(request, pid)
    if status is not None and status not in ("open", "in_progress", "done"):
        raise HttpError(400, "Invalid status")
    try:
        aid = int(assignee_id) if assignee_id is not None else None
    except ValueError:
        raise HttpError(400, "Invalid assignee_id")
    rows = services.list_actions(pid, status, aid, overdue == "true", (q or "").strip())
    return [services.serialize_action_row(a) for a in rows]


@router.get("/projects/{pid}/corrective-actions/summary", response=dict)
def actions_summary(request, pid: int):
    get_project_or_404(request, pid)
    return services.summary(pid)
