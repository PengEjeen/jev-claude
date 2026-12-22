from ninja.errors import HttpError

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
