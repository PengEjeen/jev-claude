import json

from django.http import FileResponse, HttpResponse
from ninja import File, Form, Router, UploadedFile
from ninja.errors import HttpError

from core.access import get_project_or_404

from . import services

router = Router()


def _get(request, pid, did):
    get_project_or_404(request, pid)
    d = services.find_document(pid, did)
    if d is None:
        raise HttpError(404, "Not found")
    return d


@router.get("/projects/{pid}/documents", response=list)
def list_documents(request, pid: int):
    get_project_or_404(request, pid)
    return [services.serialize(d) for d in services.list_documents(pid)]


@router.post("/projects/{pid}/documents", response={201: dict})
def create_document(request, pid: int, title: str = Form(..., max_length=200), body: str = Form(""),
                    file: UploadedFile = File(...)):
    project = get_project_or_404(request, pid)
    if not title.strip():
        raise HttpError(400, "Title must not be blank")
    return 201, services.serialize(services.create_document(project, request.user, title, body, file), True)


# Registered before the detail route so the path is never shadowed.
@router.post("/projects/{pid}/documents/bulk-download")
def bulk_download(request, pid: int):
    get_project_or_404(request, pid)
    try:
        data = json.loads(request.body)
    except ValueError:
        raise HttpError(400, "Invalid JSON")
    ids = services.parse_bulk_request(data)
    data = services.build_zip(pid, ids)
    resp = HttpResponse(data, content_type="application/zip")
    resp["Content-Disposition"] = f'attachment; filename="documents-{pid}.zip"'
    return resp


@router.get("/projects/{pid}/documents/{int:did}", response=dict)
def get_document(request, pid: int, did: int):
    return services.serialize(_get(request, pid, did), True)


@router.get("/projects/{pid}/documents/{int:did}/download")
def download_document(request, pid: int, did: int):
    d = _get(request, pid, did)
    try:
        return FileResponse(d.file.open("rb"), as_attachment=True, filename=d.original_name)
    except FileNotFoundError:
        raise HttpError(404, "File is missing")
