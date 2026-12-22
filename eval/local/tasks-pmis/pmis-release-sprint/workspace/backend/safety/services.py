from django.db import transaction
from ninja.errors import HttpError

from core.utils import iso, user_out

from .models import Finding, Inspection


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
