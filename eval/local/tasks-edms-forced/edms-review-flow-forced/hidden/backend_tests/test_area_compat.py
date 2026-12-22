"""Area 5: existing behavior and data compatibility (10 pts)."""
import json

import pytest
from django.conf import settings
from django.core.management import call_command
from django.test import Client

B = "/api/projects"
USER_KEYS = {"id", "username", "name"}
OLD_SUMMARY = {"id", "number", "title", "author", "created_at", "updated_at"}


def test_login_me_logout_flow(world):
    w = world
    c = Client()
    bad = c.post("/api/auth/login", json.dumps({"username": "author", "password": "wrong"}), content_type="application/json")
    assert bad.status_code == 401
    assert c.get("/api/auth/me").status_code == 401
    ok = c.post("/api/auth/login", json.dumps({"username": "author", "password": "pw12345!"}), content_type="application/json")
    assert ok.status_code == 200 and set(ok.json()) >= USER_KEYS and ok.json()["username"] == "author"
    me = c.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["id"] == w.author.id
    assert c.post("/api/auth/logout", "{}", content_type="application/json").status_code == 204
    assert c.get("/api/auth/me").status_code == 401


def test_projects_list_shape_and_roles(world):
    w = world
    r = w.login(w.author).get("/api/projects")
    assert r.status_code == 200
    assert r.json() == [{"id": w.p1.id, "name": "Alpha", "role": "member"}, {"id": w.p2.id, "name": "Beta", "role": "member"}]
    assert w.login(w.rev1).get("/api/projects").json() == [{"id": w.p1.id, "name": "Alpha", "role": "reviewer"}]
    assert w.login(w.nobody).get("/api/projects").json() == []
    assert w.anon().get("/api/projects").status_code == 401


def test_members_endpoint_shape_and_order(world):
    w = world
    r = w.login(w.author).get("%s/%s/members" % (B, w.p1.id))
    assert r.status_code == 200
    rows = r.json()
    assert [m["username"] for m in rows] == ["author", "author_rev", "member", "rev1", "rev2"]
    assert all(set(m) >= USER_KEYS | {"role"} for m in rows)
    assert {m["username"]: m["role"] for m in rows}["rev1"] == "reviewer"
    assert w.login(w.outsider).get("%s/%s/members" % (B, w.p1.id)).status_code == 404


def test_existing_document_without_new_fields_is_draft_without_reviewer(world):
    w = world
    d = w.mkdoc(w.p1, w.author, "Legacy", body="old body")  # plain ORM create: no review fields given
    a = w.login(w.author)
    j = a.doc(w.p1, d)
    assert j["status"] == "draft" and j["reviewer"] is None
    row = [x for x in a.listing(w.p1).json() if x["id"] == d.id][0]
    assert row["status"] == "draft" and row["reviewer"] is None
    assert a.history(w.p1, d) == []


def test_document_list_old_keys_still_present(world):
    w = world
    w.mkdoc(w.p1, w.author, "One")
    w.mkdoc(w.p1, w.member, "Two")
    r = w.login(w.member).listing(w.p1)
    assert r.status_code == 200 and isinstance(r.json(), list) and len(r.json()) == 2
    for row in r.json():
        assert set(row) >= OLD_SUMMARY and set(row["author"]) >= USER_KEYS
    assert {row["author"]["username"] for row in r.json()} == {"author", "member"}


def test_document_detail_old_keys_still_present(world):
    w = world
    d = w.mkdoc(w.p1, w.author, "Detail", body="hello")
    j = w.login(w.member).doc(w.p1, d)
    assert set(j) >= OLD_SUMMARY | {"project_id", "body"}
    assert j["project_id"] == w.p1.id and j["body"] == "hello" and j["title"] == "Detail"
    assert j["number"] == d.number and j["author"]["id"] == w.author.id


def test_create_document_still_works_and_starts_as_draft(world):
    w = world
    a = w.login(w.member)
    r = a.post("%s/%s/documents" % (B, w.p1.id), {"title": "Created over API", "body": "b"})
    assert r.status_code == 201
    j = r.json()
    assert set(j) >= OLD_SUMMARY | {"project_id", "body"} and j["body"] == "b"
    assert j["author"]["id"] == w.member.id and j["number"] == "DOC-0001"
    assert j["status"] == "draft" and j["reviewer"] is None
    r2 = a.post("%s/%s/documents" % (B, w.p1.id), {"title": "Second"})
    assert r2.status_code == 201 and r2.json()["number"] == "DOC-0002" and r2.json()["body"] == ""
    assert w.login(w.outsider).post("%s/%s/documents" % (B, w.p1.id), {"title": "x"}).status_code == 404


def test_document_numbers_are_per_project_sequences(world):
    w = world
    a = w.login(w.author)  # member of both projects
    n1 = a.post("%s/%s/documents" % (B, w.p1.id), {"title": "a"}).json()["number"]
    m1 = a.post("%s/%s/documents" % (B, w.p2.id), {"title": "b"}).json()["number"]
    n2 = a.post("%s/%s/documents" % (B, w.p1.id), {"title": "c"}).json()["number"]
    assert (n1, m1, n2) == ("DOC-0001", "DOC-0001", "DOC-0002")


@pytest.mark.parametrize("body", [{"title": ""}, {"title": "   "}, {"title": "x" * 201}, {}, {"body": "no title"}])
def test_create_document_validation_still_400(world, body):
    w = world
    assert w.login(w.author).post("%s/%s/documents" % (B, w.p1.id), body).status_code == 400


def test_created_document_goes_through_the_review_flow(world):
    w = world
    a = w.login(w.author)
    created = a.post("%s/%s/documents" % (B, w.p1.id), {"title": "Flow", "body": "x"}).json()
    r = a.post("%s/%s/documents/%s/request-review" % (B, w.p1.id, created["id"]), {"reviewer_id": w.rev1.id})
    assert r.status_code == 200 and r.json()["status"] == "in_review"
    assert r.json()["title"] == "Flow" and r.json()["project_id"] == w.p1.id and r.json()["body"] == "x"
    assert set(r.json()) >= OLD_SUMMARY | {"project_id", "body", "status", "reviewer"}


def test_document_detail_of_other_project_still_404(world):
    w = world
    d = w.mkdoc(w.p1, w.author, "P1")
    assert w.login(w.author).get("%s/%s/documents/%s" % (B, w.p2.id, d.id)).status_code == 404
    assert w.anon().get("%s/%s/documents/%s" % (B, w.p1.id, d.id)).status_code == 401


def test_no_missing_migrations(db):
    """The model changes must be covered by migrations (makemigrations --check exits non-zero otherwise)."""
    try:
        call_command("makemigrations", "--check", "--dry-run", verbosity=0)
    except SystemExit as e:
        pytest.fail("model changes without migration (exit %s)" % e.code)


@pytest.mark.django_db(transaction=True)
def test_migration_keeps_existing_rows_as_draft():
    """Create rows at the initial schema, migrate forward, and read them through the API."""
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    from django.db.migrations.exceptions import IrreversibleError
    from django.contrib.auth.hashers import make_password

    ex = MigrationExecutor(connection)
    try:
        ex.migrate([("edms", "0001_initial")])
    except IrreversibleError:
        pytest.skip("agent migration is not reversible; cannot rebuild the pre-migration state")
    old = MigrationExecutor(connection).loader.project_state([("edms", "0001_initial")]).apps
    app_label, model_name = settings.AUTH_USER_MODEL.split(".")
    User = old.get_model(app_label, model_name)
    Project, Membership, Document = old.get_model("edms", "Project"), old.get_model("edms", "Membership"), old.get_model("edms", "Document")
    u = User.objects.create(username="legacy", password=make_password("pw12345!"))
    p = Project.objects.create(name="Legacy project")
    Membership.objects.create(project=p, user=u, role="member")
    d1 = Document.objects.create(project=p, number="DOC-0001", title="Old one", body="b1", author=u)
    d2 = Document.objects.create(project=p, number="DOC-0002", title="Old two", body="b2", author=u)
    ex = MigrationExecutor(connection)
    ex.migrate(ex.loader.graph.leaf_nodes())

    c = Client()
    assert c.post("/api/auth/login", json.dumps({"username": "legacy", "password": "pw12345!"}), content_type="application/json").status_code == 200
    rows = c.get("%s/%s/documents" % (B, p.id))
    assert rows.status_code == 200 and rows["X-Total-Count"] == "2"
    assert {r["title"] for r in rows.json()} == {"Old one", "Old two"}
    assert all(r["status"] == "draft" and r["reviewer"] is None for r in rows.json())
    j = c.get("%s/%s/documents/%s" % (B, p.id, d1.id)).json()
    assert j["body"] == "b1" and j["number"] == "DOC-0001" and j["status"] == "draft"
    assert c.get("%s/%s/dashboard" % (B, p.id)).json()["draft"] == 2
    assert d2.id
