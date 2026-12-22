"""Self-contained helpers for the ticket A hidden tests (only base models: core.Project/Membership, edms.Document)."""
import io
import json
import zipfile

import pytest
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import Client

from core.models import Membership, Project
from edms.models import Document

PW = "pass1234"


@pytest.fixture(autouse=True)
def _media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path / "media")
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # speed only


class World:
    def __init__(self):
        U = get_user_model()
        self.users = {n: U.objects.create_user(username=n, password=PW) for n in ("mgr", "mem", "outsider", "both")}
        self.p1 = Project.objects.create(name="Alpha")
        self.p2 = Project.objects.create(name="Beta")
        Membership.objects.create(project=self.p1, user=self.users["mgr"], role="manager")
        Membership.objects.create(project=self.p1, user=self.users["mem"], role="member")
        Membership.objects.create(project=self.p1, user=self.users["both"], role="member")
        Membership.objects.create(project=self.p2, user=self.users["both"], role="member")
        self._n = {}

    def doc(self, project, name, content=b"data", number=None):
        """A document with a real stored file; original_name is `name` (the stored name may differ)."""
        n = self._n[project.id] = self._n.get(project.id, 0) + 1
        return Document.objects.create(
            project=project, number=number or f"DOC-{n:04d}", title=f"t{n}", author=self.users["mgr"],
            file=ContentFile(content, name=f"stored_{n}.bin"), original_name=name)

    def client(self, username=None):
        c = Client()
        if username:
            r = c.post("/api/auth/login", {"username": username, "password": PW}, content_type="application/json")
            assert r.status_code == 200
        return c

    def bulk(self, who, project, body, raw=None):
        pid = project if isinstance(project, int) else project.id
        c = self.client(who) if isinstance(who, (str, type(None))) else who
        data = raw if raw is not None else json.dumps(body)
        return c.post(f"/api/projects/{pid}/documents/bulk-download", data, content_type="application/json")


@pytest.fixture
def w(db):
    return World()


def body_bytes(resp):
    return b"".join(resp.streaming_content) if getattr(resp, "streaming", False) else resp.content


def unzip(resp):
    """{entry name: bytes}; asserts the answer is a valid zip."""
    assert resp.status_code == 200, body_bytes(resp)[:300]
    assert resp["Content-Type"].split(";")[0].strip() == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(body_bytes(resp)))
    assert z.testzip() is None
    names = z.namelist()
    assert len(names) == len(set(names)), names
    return {n: z.read(n) for n in names}


def assert_no_zip(resp):
    assert resp["Content-Type"].split(";")[0].strip() != "application/zip"
    assert not body_bytes(resp).startswith(b"PK")
    assert "Content-Disposition" not in resp or "attachment" not in resp["Content-Disposition"]


def detail(resp):
    d = json.loads(body_bytes(resp))
    assert isinstance(d["detail"], str)
    return d["detail"]
