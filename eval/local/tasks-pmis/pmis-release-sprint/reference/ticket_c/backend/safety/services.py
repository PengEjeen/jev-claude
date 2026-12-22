from datetime import date, datetime, timezone

from django.contrib.auth import get_user_model
from django.db import transaction
from ninja.errors import HttpError

from core.utils import iso, user_out

from .models import ActionHistory, CorrectiveAction, Finding, Inspection


def serialize_inspection(i):
    return {"id": i.id, "project_id": i.project_id, "title": i.title, "inspected_on": i.inspected_on.isoformat(),
            "inspector": user_out(i.inspector), "created_at": iso(i.created_at)}


def serialize_finding(f):
    return {"id": f.id, "project_id": f.project_id, "inspection_id": f.inspection_id, "number": f.number,
            "description": f.description, "severity": f.severity, "created_at": iso(f.created_at)}


def list_inspections(pid):
    return Inspection.objects.filter(project_id=pid).select_related("inspector").order_by("-inspected_on", "-id")


def find_inspection(pid, iid):
    return Inspection.objects.select_related("inspector").filter(project_id=pid, id=iid).first()


def list_findings(pid, inspection_id=None):
    qs = Finding.objects.filter(project_id=pid).order_by("id")
    return qs.filter(inspection_id=inspection_id) if inspection_id is not None else qs


def find_finding(pid, fid):
    return Finding.objects.filter(project_id=pid, id=fid).first()


def create_inspection(project, user, title, inspected_on):
    if not title.strip():
        raise HttpError(400, "Title must not be blank")
    return Inspection.objects.create(project=project, title=title, inspected_on=inspected_on, inspector=user)


def create_finding(project, inspection_id, description, severity):
    inspection = find_inspection(project.id, inspection_id)
    if inspection is None:
        raise HttpError(400, "Unknown inspection")
    if not description.strip():
        raise HttpError(400, "Description must not be blank")
    with transaction.atomic():
        last = max((int(n[4:]) for n in Finding.objects.filter(project=project).values_list("number", flat=True)), default=0)
        return Finding.objects.create(project=project, inspection=inspection, number=f"FND-{last + 1:04d}",
                                      description=description, severity=severity)


# ---- corrective actions ----
def today():
    return datetime.now(timezone.utc).date()


def serialize_action(a):
    return {"id": a.id, "finding_id": a.finding_id, "assignee": user_out(a.assignee), "due_date": a.due_date.isoformat(),
            "status": a.status, "completion_note": a.completion_note, "completed_at": iso(a.completed_at) if a.completed_at else None,
            "overdue": a.status != "done" and a.due_date < today(), "created_at": iso(a.created_at), "updated_at": iso(a.updated_at)}


def serialize_history(h):
    return {"id": h.id, "actor": user_out(h.actor), "from_status": h.from_status, "to_status": h.to_status,
            "note": h.note, "created_at": iso(h.created_at)}


def find_action(pid, fid):
    return CorrectiveAction.objects.select_related("assignee").filter(project_id=pid, finding_id=fid).first()


def _log(action, actor, frm, to, note=""):
    ActionHistory.objects.create(action=action, actor=actor, from_status=frm, to_status=to, note=note)


def put_action(project, finding, actor, assignee_id, due_date):
    if not isinstance(assignee_id, int) or isinstance(assignee_id, bool) or not isinstance(due_date, str):
        raise HttpError(400, "assignee_id and due_date are required")
    try:
        due = date.fromisoformat(due_date)
    except ValueError:
        raise HttpError(400, "due_date must be YYYY-MM-DD")
    assignee = get_user_model().objects.filter(id=assignee_id, memberships__project=project).first()
    if assignee is None:
        raise HttpError(400, "Assignee must be a project member")
    with transaction.atomic():
        action = CorrectiveAction.objects.select_for_update().filter(finding=finding).first()
        if action is None:
            action = CorrectiveAction.objects.create(finding=finding, project=project, assignee=assignee, due_date=due)
            _log(action, actor, None, "open")
        else:
            if action.status == "done":
                raise HttpError(409, "A finished action cannot be changed")
            action.assignee, action.due_date = assignee, due
            action.save()
            _log(action, actor, action.status, action.status, f"reassigned to {assignee.username} due {due.isoformat()}")
    return find_action(project.id, finding.id)


ALLOWED = {("open", "in_progress"), ("in_progress", "done"), ("open", "done")}


def change_status(action_id, actor, is_manager, status, note):
    with transaction.atomic():
        action = CorrectiveAction.objects.select_for_update().get(id=action_id)
        if not (is_manager or action.assignee_id == actor.id):
            raise HttpError(403, "Only the assignee or a manager may change the status")
        if status not in ("in_progress", "done"):
            raise HttpError(400, "status must be in_progress or done")
        note = (note or "").strip() if isinstance(note, str) or note is None else None
        if note is None:
            raise HttpError(400, "note must be a string")
        if status == "done" and not note:
            raise HttpError(400, "A completion note is required")
        if (action.status, status) not in ALLOWED:
            raise HttpError(409, f"Cannot change status from {action.status} to {status}")
        frm = action.status
        action.status = status
        if status == "done":
            action.completion_note, action.completed_at = note, datetime.now(timezone.utc)
        action.save()
        _log(action, actor, frm, status, note)


def list_history(action):
    return [serialize_history(h) for h in action.history.select_related("actor").order_by("id")]


def list_actions(pid, status=None, assignee_id=None, overdue=False, q=""):
    qs = CorrectiveAction.objects.filter(project_id=pid).select_related("assignee", "finding")
    if status:
        qs = qs.filter(status=status)
    if assignee_id is not None:
        qs = qs.filter(assignee_id=assignee_id)
    if overdue:
        qs = qs.filter(due_date__lt=today()).exclude(status="done")
    if q:
        qs = qs.filter(finding__description__icontains=q)
    return qs.order_by("due_date", "id")


def serialize_action_row(a):
    f = a.finding
    return {**serialize_action(a), "finding": {"id": f.id, "number": f.number, "description": f.description, "severity": f.severity}}


def summary(pid):
    actions = list(CorrectiveAction.objects.filter(project_id=pid).select_related("assignee"))
    out = {"total": len(actions), "open": 0, "in_progress": 0, "done": 0, "overdue": 0}
    by = {}
    for a in actions:
        out[a.status] += 1
        od = a.status != "done" and a.due_date < today()
        out["overdue"] += od
        row = by.setdefault(a.assignee_id, {"assignee_id": a.assignee_id, "username": a.assignee.username, "total": 0, "overdue": 0})
        row["total"] += 1
        row["overdue"] += od
    out["by_assignee"] = sorted(by.values(), key=lambda r: r["username"])
    return out
