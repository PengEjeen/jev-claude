import csv
import re
from datetime import date, timedelta

from django.http import HttpResponse
from django.utils import timezone
from ninja.errors import HttpError

from core.models import Membership
from core.utils import iso, user_out

from .models import Followup, Meeting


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


# ---- follow-ups ----

def serialize_followup(f, with_meeting=False):
    out = {"id": f.id, "meeting_id": f.meeting_id, "assignee": user_out(f.assignee), "description": f.description,
           "due_date": f.due_date.isoformat(), "done": f.done, "done_at": iso(f.done_at) if f.done_at else None,
           "created_at": iso(f.created_at), "updated_at": iso(f.updated_at)}
    if with_meeting:
        out["meeting"] = {"id": f.meeting_id, "title": f.meeting.title, "held_on": f.meeting.held_on.isoformat()}
    return out


def parse_date(value, name):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise HttpError(400, f"{name} must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HttpError(400, f"{name} must be a valid date")


def parse_int(value, name):
    if isinstance(value, bool) or not isinstance(value, int):
        raise HttpError(400, f"{name} must be an integer")
    return value


def clean_followup(pid, data, partial):
    """Validate a raw JSON body (done after the 404 checks, hence not a Ninja Schema); returns model field values."""
    if not isinstance(data, dict):
        raise HttpError(400, "JSON object expected")
    out = {}
    if "description" in data or not partial:
        d = data.get("description")
        if not isinstance(d, str) or not d.strip() or len(d) > 500:
            raise HttpError(400, "description must be 1 to 500 characters and not blank")
        out["description"] = d
    if "assignee_id" in data or not partial:
        uid = parse_int(data.get("assignee_id"), "assignee_id")
        if not Membership.objects.filter(project_id=pid, user_id=uid).exists():
            raise HttpError(400, "assignee must be a member of the project")
        out["assignee_id"] = uid
    if "due_date" in data or not partial:
        out["due_date"] = parse_date(data.get("due_date"), "due_date")
    if "done" in data:
        if not isinstance(data["done"], bool):
            raise HttpError(400, "done must be true or false")
        out["done"] = data["done"]
    return out


def create_followup(meeting, fields):
    return Followup.objects.create(meeting=meeting, **fields)


def update_followup(f, fields):
    if "done" in fields and fields["done"] != f.done:
        f.done_at = timezone.now() if fields["done"] else None
    for k, v in fields.items():
        setattr(f, k, v)
    f.save()
    return f


def find_followup(pid, fid):
    return Followup.objects.select_related("assignee", "meeting").filter(meeting__project_id=pid, id=fid).first()


def _base(pid):
    return Followup.objects.select_related("assignee", "meeting").filter(meeting__project_id=pid)


def list_for_meeting(pid, mid):
    return _base(pid).filter(meeting_id=mid).order_by("id")


def list_for_project(pid, params):
    qs = _base(pid)
    if "from" in params:
        qs = qs.filter(meeting__held_on__gte=parse_date(params["from"], "from"))
    if "to" in params:
        qs = qs.filter(meeting__held_on__lte=parse_date(params["to"], "to"))
    if "assignee_id" in params:
        qs = qs.filter(assignee_id=parse_int_str(params["assignee_id"], "assignee_id"))
    if "done" in params:
        if params["done"] not in ("true", "false"):
            raise HttpError(400, "done must be true or false")
        qs = qs.filter(done=params["done"] == "true")
    return qs.order_by("-meeting__held_on", "-id")


def parse_int_str(value, name):
    if not re.fullmatch(r"-?\d+", value.strip()):
        raise HttpError(400, f"{name} must be an integer")
    return int(value)


# ---- weekly report ----

def parse_week(params):
    start = parse_date(params.get("week_start"), "week_start")
    if start.weekday() != 0:
        raise HttpError(400, "week_start must be a Monday")
    return start, start + timedelta(days=6)


def _week_followups(pid, start, end):
    return _base(pid).filter(meeting__held_on__gte=start, meeting__held_on__lte=end)


def weekly_summary(pid, start, end):
    fus = list(_week_followups(pid, start, end))
    by = {}
    for f in fus:
        row = by.setdefault(f.assignee_id, {"assignee_id": f.assignee_id, "username": f.assignee.username, "total": 0, "done": 0})
        row["total"] += 1
        row["done"] += f.done
    done = sum(f.done for f in fus)
    return {"week_start": start.isoformat(), "week_end": end.isoformat(),
            "meetings": Meeting.objects.filter(project_id=pid, held_on__gte=start, held_on__lte=end).count(),
            "followups_total": len(fus), "followups_done": done, "followups_open": len(fus) - done,
            "by_assignee": sorted(by.values(), key=lambda r: r["username"])}


def weekly_csv(pid, start, end):
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="weekly-report-{start.isoformat()}.csv"'
    w = csv.writer(resp)
    w.writerow(["meeting_date", "meeting_title", "assignee", "description", "due_date", "done"])
    for f in _week_followups(pid, start, end).order_by("meeting__held_on", "id"):
        w.writerow([f.meeting.held_on.isoformat(), f.meeting.title, f.assignee.username, f.description,
                    f.due_date.isoformat(), "yes" if f.done else "no"])
    return resp
