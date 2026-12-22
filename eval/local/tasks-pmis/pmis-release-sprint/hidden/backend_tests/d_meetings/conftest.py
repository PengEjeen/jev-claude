"""Self-contained fixtures for the ticket D hidden tests (base models + public HTTP API only)."""
import csv
import datetime as dt
import io
import json

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from core.models import Membership, Project
from meetings.models import Meeting

PW = "pw-123456"
MON = dt.date(2026, 3, 2)  # a Monday
assert MON.weekday() == 0


class Api:
    def __init__(self, client):
        self.c = client

    def _send(self, method, path, body=None):
        kw = {} if body is None else {"data": json.dumps(body), "content_type": "application/json"}
        return getattr(self.c, method)(path, **kw)

    def get(self, path, **params):
        return self.c.get(path, params)

    def post(self, path, body=None):
        return self._send("post", path, body)

    def patch(self, path, body=None):
        return self._send("patch", path, body)


class World:
    """Users are created so that alphabetical order differs from id order."""

    def __init__(self):
        U = get_user_model()
        self.u = {n: U.objects.create_user(n, password=PW, first_name=n.title()) for n in ["carol", "alice", "bob", "dave", "erin", "zed"]}
        self.P = Project.objects.create(name="PA")
        self.Q = Project.objects.create(name="QB")
        for n, role in [("alice", "manager"), ("bob", "member"), ("carol", "member"), ("dave", "member")]:
            Membership.objects.create(project=self.P, user=self.u[n], role=role)
        for n, role in [("erin", "manager"), ("dave", "member"), ("carol", "member")]:
            Membership.objects.create(project=self.Q, user=self.u[n], role=role)
        self._api = {}

    def api(self, name):
        if name not in self._api:
            c = Client()
            r = c.post("/api/auth/login", json.dumps({"username": name, "password": PW}), content_type="application/json")
            assert r.status_code == 200, r.content
            self._api[name] = Api(c)
        return self._api[name]

    anon = property(lambda self: Api(Client()))

    def meeting(self, project, day, title="Meeting", author="alice"):
        if isinstance(day, str):
            day = dt.date.fromisoformat(day)
        return Meeting.objects.create(project=project, title=title, held_on=day, body="", author=self.u[author])

    def fu(self, project, meeting, assignee, desc, due="2026-04-01", who="alice", done=False):
        a = self.api(who)
        r = a.post(f"/api/projects/{project.id}/meetings/{meeting.id}/followups",
                   {"assignee_id": self.u[assignee].id, "description": desc, "due_date": due})
        assert r.status_code == 201, r.content
        j = r.json()
        if done:
            r = a.patch(f"/api/projects/{project.id}/followups/{j['id']}", {"done": True})
            assert r.status_code == 200, r.content
            j = r.json()
        return j


@pytest.fixture(autouse=True)
def _fast_hash(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def w(db):
    return World()


@pytest.fixture
def board(w):
    """Project P: four meetings (last has no follow-ups), five follow-ups, f1 and f4 done."""
    m1 = w.meeting(w.P, "2026-03-02", "Kickoff")
    m2 = w.meeting(w.P, "2026-03-09", "Coord")
    m3 = w.meeting(w.P, "2026-03-16", "Review")
    m4 = w.meeting(w.P, "2026-03-23", "Empty")
    f1 = w.fu(w.P, m1, "bob", "Order steel", "2026-03-10", done=True)
    f2 = w.fu(w.P, m1, "carol", "Book crane", "2026-03-11")
    f3 = w.fu(w.P, m2, "bob", "Check rebar", "2026-03-12")
    f4 = w.fu(w.P, m3, "carol", "Sign off", "2026-03-20", done=True)
    f5 = w.fu(w.P, m3, "bob", "Update plan", "2026-03-21")
    return {"m": [m1, m2, m3, m4], "f": [f1, f2, f3, f4, f5]}


def pu(w, suffix=""):
    return f"/api/projects/{w.P.id}{suffix}"


def parse_csv(resp):
    text = resp.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    return text, rows[0], rows[1:]


def ids(items):
    return [i["id"] for i in items]
