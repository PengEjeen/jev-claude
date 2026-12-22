"""Self-contained fixtures for the ticket C grading tests. Only base models are used."""
import datetime
import json

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

J = "application/json"


def today():
    return datetime.datetime.now(datetime.timezone.utc).date()


def day(offset):
    return (today() + datetime.timedelta(days=offset)).isoformat()


@pytest.fixture(autouse=True)
def _media_and_midnight(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # speed only
    now = datetime.datetime.now(datetime.timezone.utc)
    if now.hour == 23 and now.minute == 59 or (now.hour == 0 and now.minute == 0 and now.second < 20):
        pytest.skip("too close to UTC midnight for date based assertions")


class World:
    """Apollo (alice manager; bob, carol, dave members) and Borealis (erin manager; carol, dave members).
    Apollo has findings f[1..6], Borealis has g[1..3]. frank belongs to no project."""

    PASSWORD = "pass1234"

    def __init__(self):
        from core.models import Membership, Project
        from safety.models import Finding, Inspection

        U = get_user_model()
        self.u = {}
        for name in ("alice", "bob", "carol", "dave", "erin", "frank"):
            self.u[name] = U.objects.create_user(username=name, password=self.PASSWORD, first_name=name.title())
        self.p1 = Project.objects.create(name="Apollo")
        self.p2 = Project.objects.create(name="Borealis")
        for proj, who in ((self.p1, [("alice", "manager"), ("bob", "member"), ("carol", "member"), ("dave", "member")]),
                          (self.p2, [("erin", "manager"), ("carol", "member"), ("dave", "member")])):
            for n, role in who:
                Membership.objects.create(project=proj, user=self.u[n], role=role)
        self.f, self.g = {}, {}
        for proj, store, count, who in ((self.p1, self.f, 6, "alice"), (self.p2, self.g, 3, "erin")):
            ins = Inspection.objects.create(project=proj, title="Walk", inspected_on=today(), inspector=self.u[who])
            for i in range(1, count + 1):
                store[i] = Finding.objects.create(
                    inspection=ins, project=proj, number=f"FND-{i:04d}",
                    description=f"Finding {i} scaffold", severity="medium")
        # distinct descriptions for search tests
        self._rename(self.f[1], "Exposed Rebar near gate")
        self._rename(self.f[2], "Missing guardrail on level 3")
        self._rename(self.f[3], "Unlabelled chemical drums")

    @staticmethod
    def _rename(f, text):
        f.description = text
        f.save()

    def login(self, name):
        c = Client()
        r = c.post("/api/auth/login", {"username": name, "password": self.PASSWORD}, content_type=J)
        assert r.status_code == 200, r.content
        return c

    def uid(self, name):
        return self.u[name].id

    # --- url helpers ---
    def base(self, pid=None):
        return f"/api/projects/{pid or self.p1.id}"

    def action_url(self, fid, pid=None):
        return f"{self.base(pid)}/findings/{fid}/action"

    # --- api helpers; c is a logged-in client ---
    def put(self, c, fnum, assignee, due, pid=None, finding=None):
        fid = finding if finding is not None else self.f[fnum].id
        body = {"assignee_id": self.uid(assignee) if isinstance(assignee, str) else assignee, "due_date": due}
        return c.put(self.action_url(fid, pid), json.dumps(body), content_type=J)

    def status(self, c, fnum, status, note="", pid=None, finding=None):
        fid = finding if finding is not None else self.f[fnum].id
        return c.post(self.action_url(fid, pid) + "/status", json.dumps({"status": status, "note": note}), content_type=J)

    def history(self, c, fnum, pid=None, finding=None):
        fid = finding if finding is not None else self.f[fnum].id
        return c.get(self.action_url(fid, pid) + "/history")

    def actions(self, c, pid=None, **params):
        q = "&".join(f"{k}={v}" for k, v in params.items())
        return c.get(f"{self.base(pid)}/corrective-actions" + (f"?{q}" if q else ""))

    def summary(self, c, pid=None):
        return c.get(f"{self.base(pid)}/corrective-actions/summary")

    def action_of(self, c, fnum, pid=None, finding=None):
        fid = finding if finding is not None else self.f[fnum].id
        rows = [a for a in self.actions(c, pid).json() if a["finding_id"] == fid]
        return rows[0] if rows else None


@pytest.fixture
def w(db):
    return World()


@pytest.fixture
def alice(w):
    return w.login("alice")


@pytest.fixture
def bob(w):
    return w.login("bob")


@pytest.fixture
def carol(w):
    return w.login("carol")
