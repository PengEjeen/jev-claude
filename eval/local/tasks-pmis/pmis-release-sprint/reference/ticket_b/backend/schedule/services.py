from django.db import transaction
from ninja.errors import HttpError

from . import csv_import
from .models import Activity


def serialize(a):
    return {"id": a.id, "project_id": a.project_id, "code": a.code, "name": a.name,
            "start_date": a.start_date.isoformat(), "end_date": a.end_date.isoformat(), "progress": a.progress}


def list_activities(pid):
    return Activity.objects.filter(project_id=pid).order_by("code")


def find_activity(pid, aid):
    return Activity.objects.filter(project_id=pid, id=aid).first()


def check(code, name, start, end):
    if not code.strip() or not name.strip():
        raise HttpError(400, "Code and name must not be blank")
    if end < start:
        raise HttpError(400, "end_date must not be before start_date")


def create_activity(project, code, name, start_date, end_date, progress):
    check(code, name, start_date, end_date)
    if Activity.objects.filter(project=project, code=code).exists():
        raise HttpError(409, "Activity code already exists")
    return Activity.objects.create(project=project, code=code, name=name, start_date=start_date,
                                   end_date=end_date, progress=progress)


def update_activity(a, changes):
    for k, v in changes.items():
        setattr(a, k, v)
    check(a.code, a.name, a.start_date, a.end_date)
    a.save()
    return a


def preview_import(pid, raw):
    """Parse and validate a CSV; returns the row objects. Writes nothing."""
    rows = csv_import.parse(raw)
    existing = set(Activity.objects.filter(project_id=pid).values_list("code", flat=True))
    return csv_import.validate(rows, existing)


def import_activities(project, raw):
    """All-or-nothing import. Returns (counts, rows); counts is None when any row has errors."""
    rows = preview_import(project.id, raw)
    if any(r["action"] == "error" for r in rows):
        return None, rows
    with transaction.atomic():
        current = {a.code: a for a in Activity.objects.filter(project=project, code__in=[r["code"] for r in rows])}
        created = updated = 0
        for r in rows:
            fields = {k: r[k] for k in ("name", "start_date", "end_date", "progress")}
            a = current.get(r["code"])
            if a:
                for k, v in fields.items():
                    setattr(a, k, v)
                a.save()
                updated += 1
            else:
                Activity.objects.create(project=project, code=r["code"], **fields)
                created += 1
    return {"created": created, "updated": updated}, rows
