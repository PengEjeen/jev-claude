"""Shared fixtures for the hidden EDMS grading tests.

Uses only the documented models (Project, Membership, Document, user model) and the HTTP API.
New fields (status, reviewer, ...) are touched only through HTTP.
"""
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.utils import timezone

PW = "pw12345!"
BASE = "/api/projects"


@pytest.fixture(autouse=True)
def _fast_hashers(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


class Api:
    """Thin JSON wrapper around a django test Client (cookies kept)."""

    def __init__(self, user=None):
        self.c = Client(raise_request_exception=False)
        self.user = user
        if user is not None:
            r = self.c.post("/api/auth/login", json.dumps({"username": user.username, "password": PW}),
                            content_type="application/json")
            assert r.status_code == 200, "login failed: %s" % r.content

    def get(self, path, **params):
        return self.c.get(path, params)

    def post(self, path, body=None):
        return self.c.post(path, json.dumps({} if body is None else body), content_type="application/json")

    # convenience wrappers
    def request_review(self, p, d, reviewer):
        rid = reviewer.id if hasattr(reviewer, "id") else reviewer
        return self.post("%s/%s/documents/%s/request-review" % (BASE, p.id, d.id), {"reviewer_id": rid})

    def approve(self, p, d, comment=None):
        return self.post("%s/%s/documents/%s/approve" % (BASE, p.id, d.id), {} if comment is None else {"comment": comment})

    def reject(self, p, d, reason="not good"):
        return self.post("%s/%s/documents/%s/reject" % (BASE, p.id, d.id), {"reason": reason})

    def doc(self, p, d):
        r = self.get("%s/%s/documents/%s" % (BASE, p.id, d.id))
        assert r.status_code == 200, r.content
        return r.json()

    def history(self, p, d):
        r = self.get("%s/%s/documents/%s/history" % (BASE, p.id, d.id))
        assert r.status_code == 200, r.content
        return r.json()

    def dashboard(self, p):
        r = self.get("%s/%s/dashboard" % (BASE, p.id))
        assert r.status_code == 200, r.content
        return r.json()

    def listing(self, p, **params):
        return self.get("%s/%s/documents" % (BASE, p.id), **params)


@pytest.fixture
def world(db):
    """P1 (Alpha): author(member), author_rev(reviewer), rev1, rev2 (reviewers), member(member).
    P2 (Beta): author(member too), outsider(member), rev_p2(reviewer).  nobody: no membership."""
    from edms.models import Document, Membership, Project

    User = get_user_model()
    w = SimpleNamespace()

    def mkuser(name):
        return User.objects.create_user(username=name, password=PW)

    for n in ("author", "author_rev", "rev1", "rev2", "member", "outsider", "rev_p2", "nobody"):
        setattr(w, n, mkuser(n))
    w.p1 = Project.objects.create(name="Alpha")
    w.p2 = Project.objects.create(name="Beta")
    for p, u, role in [(w.p1, w.author, "member"), (w.p1, w.author_rev, "reviewer"), (w.p1, w.rev1, "reviewer"),
                       (w.p1, w.rev2, "reviewer"), (w.p1, w.member, "member"),
                       (w.p2, w.author, "member"), (w.p2, w.outsider, "member"), (w.p2, w.rev_p2, "reviewer")]:
        Membership.objects.create(project=p, user=u, role=role)

    def mkdoc(project, author, title="Doc", body=""):
        n = Document.objects.filter(project=project).count() + 1
        return Document.objects.create(project=project, number="DOC-%04d" % n, title=title, body=body, author=author)

    w.mkdoc = mkdoc
    w.login = lambda user: Api(user)
    w.anon = lambda: Api()
    w.set_updated = lambda doc, dt: Document.objects.filter(pk=doc.pk).update(updated_at=dt)

    # drive documents into a status using only the public endpoints
    def in_review(doc, reviewer=None, project=None):
        project = project or w.p1
        r = Api(doc.author).request_review(project, doc, reviewer or w.rev1)
        assert r.status_code == 200, r.content
        return doc

    def rejected(doc, reviewer=None, project=None, reason="needs work"):
        project = project or w.p1
        reviewer = reviewer or w.rev1
        in_review(doc, reviewer, project)
        r = Api(reviewer).reject(project, doc, reason)
        assert r.status_code == 200, r.content
        return doc

    def approved(doc, reviewer=None, project=None, comment="ok"):
        project = project or w.p1
        reviewer = reviewer or w.rev1
        in_review(doc, reviewer, project)
        r = Api(reviewer).approve(project, doc, comment)
        assert r.status_code == 200, r.content
        return doc

    w.in_review, w.rejected, w.approved = in_review, rejected, approved
    w.now = timezone.now()
    w.delta = timedelta
    return w
