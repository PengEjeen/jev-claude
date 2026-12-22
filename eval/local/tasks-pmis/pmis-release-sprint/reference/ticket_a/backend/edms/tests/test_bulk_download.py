import io
import json
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile

from edms.models import Document


def bulk(c, pid, body):
    return c.post(f"/api/projects/{pid}/documents/bulk-download", json.dumps(body), content_type="application/json")


def upload(c, pid, name, data):
    return c.post(f"/api/projects/{pid}/documents", {"title": name, "file": SimpleUploadedFile(name, data)}).json()["id"]


def names(r):
    return zipfile.ZipFile(io.BytesIO(r.content)).namelist()


def test_all_and_selected(login, pids):
    c, pid = login("bob"), pids["Apollo"]
    r = bulk(c, pid, {"all": True})
    assert r.status_code == 200 and r["Content-Type"] == "application/zip"
    assert r["Content-Disposition"] == f'attachment; filename="documents-{pid}.zip"'
    assert len(names(r)) == 4


def test_collisions_in_id_order(login, pids):
    c, pid = login("alice"), pids["Apollo"]
    ids = [upload(c, pid, n, d) for n, d in [("x.txt", b"1"), ("x.txt", b"2"), ("x.txt", b"3"), ("noext", b"4"), ("noext", b"5")]]
    r = bulk(c, pid, {"document_ids": ids[::-1]})
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert z.namelist() == ["x.txt", "x (2).txt", "x (3).txt", "noext", "noext (2)"]
    assert z.read("x (3).txt") == b"3"


def test_errors(login, pids):
    c, pid = login("alice"), pids["Apollo"]
    for body in [{}, {"all": True, "document_ids": [1]}, {"document_ids": []}, {"document_ids": [1, 1]}, {"document_ids": ["1"]}, {"all": False}]:
        assert bulk(c, pid, body).status_code == 400
    assert bulk(c, pid, {"document_ids": [999999]}).status_code == 404
    assert bulk(login("erin"), pid, {"all": True}).status_code == 404
    d = Document.objects.filter(project_id=pid).order_by("id")[2]
    d.file.storage.delete(d.file.name)
    r = bulk(c, pid, {"all": True})
    assert r.status_code == 409 and d.number in r.json()["detail"]
