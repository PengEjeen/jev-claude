from django.db import transaction

from core.utils import iso, user_out

from .models import Document


def serialize(d, with_detail=False):
    out = {"id": d.id, "number": d.number, "title": d.title, "original_name": d.original_name,
           "author": user_out(d.author), "created_at": iso(d.created_at), "updated_at": iso(d.updated_at)}
    if with_detail:
        out.update(project_id=d.project_id, body=d.body)
    return out


def list_documents(pid):
    return Document.objects.filter(project_id=pid).select_related("author").order_by("id")


def find_document(pid, did):
    return Document.objects.select_related("author").filter(project_id=pid, id=did).first()


def create_document(project, user, title, body, upload):
    with transaction.atomic():
        last = max((int(n[4:]) for n in Document.objects.filter(project=project).values_list("number", flat=True)), default=0)
        return Document.objects.create(project=project, number=f"DOC-{last + 1:04d}", title=title, body=body,
                                       author=user, file=upload, original_name=upload.name)
