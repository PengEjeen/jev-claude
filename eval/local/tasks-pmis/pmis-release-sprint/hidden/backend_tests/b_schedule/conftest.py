"""Self-contained fixtures for the ticket B (schedule CSV import) hidden tests. Only base models are used."""
import csv
import io

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

HEADER = ["code", "name", "start_date", "end_date", "progress"]


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # speed only


@pytest.fixture
def world(db):
    """Projects P1/P2/P3 and users. mgr: manager of P1, plain member of P2. mgr2: manager of P2.
    mem: member of P1. outsider: member of P3 only. Existing activities in P1 and P2 (EX-1 exists in both)."""
    from core.models import Membership, Project
    from schedule.models import Activity

    User = get_user_model()
    u = {n: User.objects.create_user(username=n, password="pw-b-1234") for n in ("bmgr", "bmgr2", "bmem", "bout")}
    p = {n: Project.objects.create(name=n) for n in ("P1", "P2", "P3")}
    for proj, user, role in [("P1", "bmgr", "manager"), ("P2", "bmgr", "member"), ("P2", "bmgr2", "manager"),
                             ("P1", "bmem", "member"), ("P3", "bout", "manager")]:
        Membership.objects.create(project=p[proj], user=u[user], role=role)
    Activity.objects.create(project=p["P1"], code="EX-1", name="Existing one", start_date="2024-01-01", end_date="2024-01-31", progress=10)
    Activity.objects.create(project=p["P1"], code="EX-2", name="Existing two", start_date="2024-02-01", end_date="2024-02-28", progress=20)
    Activity.objects.create(project=p["P2"], code="EX-1", name="Other project one", start_date="2023-05-01", end_date="2023-05-02", progress=99)
    Activity.objects.create(project=p["P2"], code="EX-9", name="Other project nine", start_date="2023-06-01", end_date="2023-06-02", progress=5)
    return {"users": u, "pid": {k: v.id for k, v in p.items()}}


@pytest.fixture
def pid(world):
    return world["pid"]


@pytest.fixture
def login(world):
    def _login(username):
        c = Client()
        r = c.post("/api/auth/login", {"username": username, "password": "pw-b-1234"}, content_type="application/json")
        assert r.status_code == 200
        return c
    return _login


@pytest.fixture
def make_csv():
    def _make(rows, header=HEADER, eol="\n", bom=False, trailing=True):
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator=eol)
        if header is not None:
            w.writerow(header)
        for r in rows:
            w.writerow(r)
        text = buf.getvalue()
        if not trailing and text.endswith(eol):
            text = text[: -len(eol)]
        return (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")
    return _make


@pytest.fixture
def send():
    """send(client, project_id, 'preview'|'import', bytes) -> response (multipart field `file`)."""
    def _send(client, project_id, kind, content, name="activities.csv"):
        url = f"/api/projects/{project_id}/activities/import" + ("/preview" if kind == "preview" else "")
        return client.post(url, {"file": SimpleUploadedFile(name, content, content_type="text/csv")})
    return _send


@pytest.fixture
def snapshot():
    """All activities of all projects as comparable tuples (including ids)."""
    def _snap():
        from schedule.models import Activity
        return sorted((a.id, a.project_id, a.code, a.name, str(a.start_date), str(a.end_date), a.progress) for a in Activity.objects.all())
    return _snap
