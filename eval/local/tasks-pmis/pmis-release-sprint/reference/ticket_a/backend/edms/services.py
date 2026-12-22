import io
import os
import zipfile

from django.db import transaction
from ninja.errors import HttpError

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


def parse_bulk_request(data):
    """Returns the id list, or None for {"all": true}; anything else is a 400."""
    if not isinstance(data, dict):
        raise HttpError(400, "Invalid request")
    if data.keys() == {"all"} and data["all"] is True:
        return None
    ids = data.get("document_ids")
    if (data.keys() != {"document_ids"} or not isinstance(ids, list) or not 1 <= len(ids) <= 200
            or any(type(i) is not int for i in ids) or len(set(ids)) != len(ids)):
        raise HttpError(400, "Provide document_ids (1-200 distinct integers) or all=true")
    return ids


def unique_names(docs):
    """original_name per document (docs in id order); repeats become 'name (2).ext', 'name (3).ext', ..."""
    used, names = set(), []
    for d in docs:
        stem, ext = os.path.splitext(d.original_name)
        name, n = d.original_name, 1
        while name in used:
            n += 1
            name = f"{stem} ({n}){ext}"
        used.add(name)
        names.append(name)
    return names


def build_zip(pid, ids):
    docs = list(Document.objects.filter(project_id=pid).order_by("id"))
    if ids is not None:
        by_id = {d.id: d for d in docs}
        if any(i not in by_id for i in ids):
            raise HttpError(404, "Document not found")
        docs = [by_id[i] for i in sorted(ids)]
    for d in docs:  # check everything first so a failure returns nothing
        if not d.file.storage.exists(d.file.name):
            raise HttpError(409, f"File of {d.number} is missing from storage")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for d, name in zip(docs, unique_names(docs)):
            with d.file.storage.open(d.file.name, "rb") as f:
                z.writestr(name, f.read())
    return buf.getvalue()
