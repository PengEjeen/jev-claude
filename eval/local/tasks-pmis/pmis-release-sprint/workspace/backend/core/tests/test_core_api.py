import json

import pytest
from django.core.management import call_command
from ninja.errors import HttpError

from core.access import require_manager


def test_login_me_logout(login, client):
    assert client.get("/api/auth/me").status_code == 401
    r = client.post("/api/auth/login", json.dumps({"username": "alice", "password": "bad"}), content_type="application/json")
    assert r.status_code == 401 and r.json() == {"detail": "Invalid credentials"}
    c = login("alice")
    assert c.get("/api/auth/me").json()["name"] == "Alice"
    assert c.post("/api/auth/logout").status_code == 204
    assert c.get("/api/auth/me").status_code == 401


def test_unauthenticated_is_401(seeded, client):
    r = client.get("/api/projects")
    assert r.status_code == 401 and r.json() == {"detail": "Not authenticated"}


def test_projects_and_members(login):
    c = login("carol")
    projects = c.get("/api/projects").json()
    assert [(p["name"], p["role"]) for p in projects] == [("Apollo", "member"), ("Borealis", "member")]
    assert [(m["username"], m["role"]) for m in c.get(f"/api/projects/{projects[0]['id']}/members").json()] == [
        ("alice", "manager"), ("bob", "member"), ("carol", "member"), ("dave", "member")]
    assert [(p["name"], p["role"]) for p in login("erin").get("/api/projects").json()] == [("Borealis", "manager")]


def test_non_member_and_unknown_project_are_404(login, pids):
    erin = login("erin")
    assert erin.get(f"/api/projects/{pids['Apollo']}/members").status_code == 404
    assert erin.get("/api/projects/9999/members").json() == {"detail": "Not found"}


def test_require_manager(login, pids):
    from django.contrib.auth import get_user_model

    class Req:
        def __init__(self, name):
            self.user = get_user_model().objects.get(username=name)

    assert require_manager(Req("alice"), pids["Apollo"]).role == "manager"
    with pytest.raises(HttpError) as e:
        require_manager(Req("bob"), pids["Apollo"])
    assert e.value.status_code == 403
    with pytest.raises(HttpError) as e:
        require_manager(Req("erin"), pids["Apollo"])
    assert e.value.status_code == 404


def test_seed_is_idempotent(seeded):
    from core.models import Membership, Project
    counts = lambda: (Project.objects.count(), Membership.objects.count())
    before = counts()
    call_command("seed_pmis")
    assert counts() == before == (2, 7)
