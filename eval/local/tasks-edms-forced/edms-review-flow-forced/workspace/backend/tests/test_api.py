import json

J = "application/json"


def post(c, url, data):
    return c.post(url, json.dumps(data), content_type=J)


def test_login_me_logout(login, client):
    assert client.get("/api/auth/me").status_code == 401
    assert post(client, "/api/auth/login", {"username": "alice", "password": "bad"}).status_code == 401
    c = login("alice")
    assert c.get("/api/auth/me").json()["name"] == "Alice"
    assert c.post("/api/auth/logout").status_code == 204
    assert c.get("/api/auth/me").status_code == 401


def test_unauthenticated_is_401(seeded, client):
    r = client.get("/api/projects")
    assert r.status_code == 401 and r.json() == {"detail": "Not authenticated"}


def test_projects_and_members(login):
    c = login("carol")
    assert [(p["name"], p["role"]) for p in c.get("/api/projects").json()] == [("Apollo", "reviewer"), ("Borealis", "reviewer")]
    pid = c.get("/api/projects").json()[0]["id"]
    assert [m["username"] for m in c.get(f"/api/projects/{pid}/members").json()] == ["alice", "bob", "carol", "dave"]
    assert [p["name"] for p in login("erin").get("/api/projects").json()] == ["Borealis"]


def test_document_list_create_detail(login):
    c = login("alice")
    pid = c.get("/api/projects").json()[0]["id"]
    docs = c.get(f"/api/projects/{pid}/documents").json()
    docs = sorted(docs, key=lambda d: d["number"])  # list order is not part of this test
    assert [d["number"] for d in docs] == ["DOC-0001", "DOC-0002", "DOC-0003"]
    assert [d["author"]["username"] for d in docs] == ["alice", "dave", "alice"]
    r = post(c, f"/api/projects/{pid}/documents", {"title": "New doc", "body": "hi"})
    assert r.status_code == 201
    d = r.json()
    assert d["number"] == "DOC-0004" and d["author"]["username"] == "alice" and d["project_id"] == pid
    assert c.get(f"/api/projects/{pid}/documents/{d['id']}").json()["body"] == "hi"
    assert post(c, f"/api/projects/{pid}/documents", {"title": "  "}).status_code == 400
    assert post(c, f"/api/projects/{pid}/documents", {"body": "x"}).status_code == 400
    assert post(c, f"/api/projects/{pid}/documents", {"title": "x" * 201}).json().keys() == {"detail"}


def test_cross_project_is_404(login):
    erin, alice = login("erin"), login("alice")
    apollo = alice.get("/api/projects").json()[0]["id"]
    borealis = erin.get("/api/projects").json()[0]["id"]
    assert erin.get(f"/api/projects/{apollo}/documents").status_code == 404
    assert erin.get(f"/api/projects/{apollo}/members").status_code == 404
    assert post(erin, f"/api/projects/{apollo}/documents", {"title": "x"}).status_code == 404
    assert erin.get(f"/api/projects/{apollo}/documents/1").status_code == 404
    assert erin.get(f"/api/projects/{borealis}/documents/1").status_code in (200, 404)
    apollo_doc = alice.get(f"/api/projects/{apollo}/documents").json()[0]["id"]
    assert erin.get(f"/api/projects/{borealis}/documents/{apollo_doc}").status_code == 404
    assert erin.get(f"/api/projects/9999/documents").json() == {"detail": "Not found"}


def test_number_sequence_per_project(login):
    dave = login("dave")
    ids = {p["name"]: p["id"] for p in dave.get("/api/projects").json()}
    assert post(dave, f"/api/projects/{ids['Borealis']}/documents", {"title": "b"}).json()["number"] == "DOC-0003"
    assert post(dave, f"/api/projects/{ids['Apollo']}/documents", {"title": "a"}).json()["number"] == "DOC-0004"


def test_seed_is_idempotent(seeded):
    from django.core.management import call_command
    from edms.models import Document
    call_command("seed_demo")
    assert Document.objects.count() == 5
