"""Seed data for the hidden frontend tests. Usage: seed.py <out.json>  (DJANGO_SETTINGS_MODULE=hidden_settings).

Projects: Alpha (25 docs for list tests), Beta (7 docs for dashboard tests), Gamma (detail/action tests).
Users (password "pw"): alice (member of all), bob and carol (reviewers), dave (member), erin (only in a 4th project).
Documents get their status via the ORM (list/dashboard data); the detail history rows are produced through the
public API so they are genuine.
"""
import json
import sys
from datetime import timedelta

import django

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.test import Client  # noqa: E402
from django.utils import timezone  # noqa: E402

from edms.models import Document, Membership, Project  # noqa: E402

PW = "pw"
User = get_user_model()
out = {"users": {}, "names": {}, "projects": {}, "docs": {}, "errors": []}

for n, first in [("alice", "Alice Author"), ("bob", "Bob Reviewer"), ("carol", "Carol Checker"),
                 ("dave", "Dave Member"), ("erin", "Erin Outside")]:
    u = User.objects.create_user(username=n, password=PW)
    for attr in ("name", "first_name"):
        if hasattr(u, attr):
            setattr(u, attr, first)
    u.save()
    out["users"][n] = u.id

U = {n: User.objects.get(pk=i) for n, i in out["users"].items()}


def project(name, roles):
    p = Project.objects.create(name=name)
    for n, role in roles.items():
        Membership.objects.create(project=p, user=U[n], role=role)
    out["projects"][name.lower()] = p.id
    return p


ROLES = {"alice": "member", "bob": "reviewer", "carol": "reviewer", "dave": "member"}
alpha, beta, gamma = project("Alpha", ROLES), project("Beta", ROLES), project("Gamma", ROLES)
project("Delta", {"erin": "member"})

now = timezone.now()


def doc(p, i, title, author="alice", status="draft", reviewer=None, key=None):
    kw = {}
    if status != "draft":
        kw["status"] = status
    if reviewer:
        kw["reviewer"] = U[reviewer]
    d = Document.objects.create(project=p, number="DOC-%04d" % i, title=title, body="body %d" % i,
                                author=U[author], **kw)
    Document.objects.filter(pk=d.pk).update(updated_at=now - timedelta(minutes=1000 - i))
    if key:
        out["docs"][key] = d.id
    return d


# Alpha: 25 docs; i%5 -> 0 approved(bob) 1 draft 2 in_review(bob) 3 in_review(carol) 4 rejected(carol)
cycle = {0: ("approved", "bob"), 1: ("draft", None), 2: ("in_review", "bob"), 3: ("in_review", "carol"),
         4: ("rejected", "carol")}
for i in range(1, 26):
    title = {3: "Budget Plan", 7: "budget review"}.get(i, "Spec %02d" % i)
    st, rv = cycle[i % 5]
    doc(alpha, i, title, status=st, reviewer=rv, key="alpha_%d" % i)

# Beta: 7 docs: 2 draft, 3 in_review (bob, bob, carol), 1 approved, 1 rejected
for i, (st, rv) in enumerate([("draft", None), ("draft", None), ("in_review", "bob"), ("in_review", "bob"),
                              ("in_review", "carol"), ("approved", "bob"), ("rejected", "carol")], 1):
    doc(beta, i, "Beta doc %d" % i, status=st, reviewer=rv, key="beta_%d" % i)

# Gamma: documents for detail tests (one per test where the test mutates)
i = 0
for key, kw in [
    ("draft_a", {}), ("draft_b", {}), ("draft_bob_author", {"author": "bob"}),
    ("inrev_view", {"status": "in_review", "reviewer": "bob"}),
    ("inrev_reject_empty", {"status": "in_review", "reviewer": "bob"}),
    ("inrev_reject", {"status": "in_review", "reviewer": "bob"}),
    ("inrev_approve", {"status": "in_review", "reviewer": "bob"}),
    ("inrev_conflict", {"status": "in_review", "reviewer": "bob"}),
    ("approved", {"status": "approved", "reviewer": "bob"}),
    ("rejected_a", {"status": "rejected", "reviewer": "bob"}),
    ("history", {}),
]:
    i += 1
    doc(gamma, i, "Gamma " + key.replace("_", " "), key=key, **kw)


def client(name):
    cl = Client(HTTP_HOST="127.0.0.1")
    r = cl.post("/api/auth/login", json.dumps({"username": name, "password": PW}), content_type="application/json")
    out["names"][name] = r.json().get("name", "") if r.status_code == 200 else ""
    return cl


A, B = client("alice"), client("bob")
for n in ("carol", "dave", "erin"):
    client(n)

# history document: draft -> in_review -> rejected -> in_review, through the real API
try:
    base = "/api/projects/%d/documents/%d/" % (gamma.id, out["docs"]["history"])
    for cl, p, b in ((A, "request-review", {"reviewer_id": U["bob"].id}), (B, "reject", {"reason": "Needs more detail"}),
                     (A, "request-review", {"reviewer_id": U["bob"].id})):
        r = cl.post(base + p, json.dumps(b), content_type="application/json")
        assert r.status_code == 200, (p, r.status_code, r.content)
except Exception as e:  # frontend tests relying on history will fail on their own
    out["errors"].append(repr(e))

json.dump(out, open(sys.argv[1], "w"))
print("seeded", {k: len(v) for k, v in out.items()})
