import os

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command


def upload(c, pid, title="New doc", name="a.txt", data=b"hello", **extra):
    return c.post(f"/api/projects/{pid}/documents", {"title": title, "file": SimpleUploadedFile(name, data), **extra})


def test_list_create_detail(login, pids):
    c, pid = login("alice"), pids["Apollo"]
    docs = c.get(f"/api/projects/{pid}/documents").json()
    assert [d["number"] for d in docs] == ["DOC-0001", "DOC-0002", "DOC-0003", "DOC-0004"]
    r = upload(c, pid, body="hi")
    assert r.status_code == 201
    d = r.json()
    assert d["number"] == "DOC-0005" and d["author"]["username"] == "alice" and d["original_name"] == "a.txt"
    assert c.get(f"/api/projects/{pid}/documents/{d['id']}").json()["body"] == "hi"


def test_create_validation(login, pids):
    c, pid = login("bob"), pids["Apollo"]
    assert upload(c, pid, title="  ").status_code == 400
    assert c.post(f"/api/projects/{pid}/documents", {"title": "x"}).status_code == 400  # file is required
    assert upload(c, pid, title="x" * 201).json() == {"detail": "Invalid request"}


def test_single_download_returns_file_bytes(login, pids):
    c, pid = login("alice"), pids["Apollo"]
    d = upload(c, pid, name="report.txt", data=b"real bytes").json()
    r = c.get(f"/api/projects/{pid}/documents/{d['id']}/download")
    assert r.status_code == 200
    assert b"".join(r.streaming_content) == b"real bytes"
    assert 'attachment; filename="report.txt"' in r["Content-Disposition"]


def test_seed_documents_have_real_files_and_shared_names(login, pids):
    from edms.models import Document
    docs = Document.objects.filter(project_id=pids["Apollo"])
    assert docs.count() == 4 and all(os.path.getsize(d.file.path) > 0 for d in docs)
    assert docs.filter(original_name="notes.txt").count() == 2
    call_command("seed_pmis")
    assert Document.objects.count() == 8


def test_missing_file_is_404(login, pids):
    from edms.models import Document
    c, pid = login("alice"), pids["Apollo"]
    d = Document.objects.filter(project_id=pid).first()
    os.remove(d.file.path)
    assert c.get(f"/api/projects/{pid}/documents/{d.id}/download").status_code == 404


def test_project_isolation(login, pids):
    erin, alice = login("erin"), login("alice")
    apollo, borealis = pids["Apollo"], pids["Borealis"]
    assert erin.get(f"/api/projects/{apollo}/documents").status_code == 404
    assert upload(erin, apollo).status_code == 404
    doc = alice.get(f"/api/projects/{apollo}/documents").json()[0]["id"]
    assert erin.get(f"/api/projects/{apollo}/documents/{doc}/download").status_code == 404
    assert erin.get(f"/api/projects/{borealis}/documents/{doc}").status_code == 404
    assert upload(erin, borealis).json()["number"] == "DOC-0005"
