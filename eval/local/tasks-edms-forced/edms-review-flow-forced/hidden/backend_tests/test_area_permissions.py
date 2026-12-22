"""Area 2: per-project permissions (20 pts)."""
import pytest

B = "/api/projects"


def _d(w):
    return w.mkdoc(w.p1, w.author, "Perm doc")


# ---- author / reviewer / other member --------------------------------------
@pytest.mark.parametrize("who", ["member", "rev1", "rev2"])
def test_non_author_member_cannot_request_review(world, who):
    w = world
    d = _d(w)
    r = w.login(getattr(w, who)).request_review(w.p1, d, w.rev2 if who != "rev2" else w.rev1)
    assert r.status_code == 403 and "detail" in r.json()
    assert w.login(w.author).doc(w.p1, d)["status"] == "draft"


def test_author_can_request_review(world):
    w = world
    assert w.login(w.author).request_review(w.p1, _d(w), w.rev1).status_code == 200


def test_reviewer_role_author_can_request_review_from_another_reviewer(world):
    w = world
    d = w.mkdoc(w.p1, w.author_rev, "Reviewer-authored")
    r = w.login(w.author_rev).request_review(w.p1, d, w.rev1)
    assert r.status_code == 200 and r.json()["reviewer"]["id"] == w.rev1.id


def test_author_cannot_pick_self_as_reviewer(world):
    w = world
    d = w.mkdoc(w.p1, w.author_rev, "Self review")
    r = w.login(w.author_rev).request_review(w.p1, d, w.author_rev)
    assert r.status_code == 400
    j = w.login(w.author_rev).doc(w.p1, d)
    assert j["status"] == "draft" and j["reviewer"] is None


def test_reviewer_must_have_reviewer_role(world):
    w = world
    d = _d(w)
    assert w.login(w.author).request_review(w.p1, d, w.member).status_code == 400
    assert w.login(w.author).doc(w.p1, d)["status"] == "draft"


def test_reviewer_must_be_project_member(world):
    w = world
    d = _d(w)
    # rev_p2 has the reviewer role, but only in project 2; nobody has no membership at all
    assert w.login(w.author).request_review(w.p1, d, w.rev_p2).status_code == 400
    assert w.login(w.author).request_review(w.p1, d, w.nobody).status_code == 400
    assert w.login(w.author).doc(w.p1, d)["reviewer"] is None


@pytest.mark.parametrize("rid", [999999, 0, -1])
def test_unknown_reviewer_id_is_400(world, rid):
    w = world
    r = w.login(w.author).post("%s/%s/documents/%s/request-review" % (B, w.p1.id, _d(w).id), {"reviewer_id": rid})
    assert r.status_code == 400


@pytest.mark.parametrize("body", [{}, {"reviewer_id": "abc"}, {"reviewer_id": None}])
def test_missing_or_malformed_reviewer_id_is_400(world, body):
    w = world
    r = w.login(w.author).post("%s/%s/documents/%s/request-review" % (B, w.p1.id, _d(w).id), body)
    assert r.status_code == 400


@pytest.mark.parametrize("action", ["approve", "reject"])
@pytest.mark.parametrize("who", ["author", "member", "rev2", "author_rev"])
def test_only_assigned_reviewer_can_decide(world, action, who):
    w = world
    d = w.in_review(_d(w), reviewer=w.rev1)
    api = w.login(getattr(w, who))
    r = api.approve(w.p1, d) if action == "approve" else api.reject(w.p1, d, "nope")
    assert r.status_code == 403
    assert w.login(w.author).doc(w.p1, d)["status"] == "in_review"


def test_previous_reviewer_loses_rights_after_reassignment(world):
    w = world
    d = w.rejected(_d(w), reviewer=w.rev1)
    w.login(w.author).request_review(w.p1, d, w.rev2)
    assert w.login(w.rev1).approve(w.p1, d).status_code == 403
    assert w.login(w.rev1).reject(w.p1, d, "x").status_code == 403
    assert w.login(w.rev2).approve(w.p1, d).status_code == 200


def test_plain_member_can_read_everything_in_project(world):
    w = world
    d = w.in_review(_d(w))
    m = w.login(w.member)
    assert m.listing(w.p1).status_code == 200
    assert m.get("%s/%s/documents/%s" % (B, w.p1.id, d.id)).status_code == 200
    assert m.get("%s/%s/documents/%s/history" % (B, w.p1.id, d.id)).status_code == 200
    assert m.get("%s/%s/dashboard" % (B, w.p1.id)).status_code == 200


# ---- outsiders / other projects ---------------------------------------------
def _outsider_calls(w, d):
    return [
        ("get", "%s/%s/documents" % (B, w.p1.id), None),
        ("get", "%s/%s/documents/%s" % (B, w.p1.id, d.id), None),
        ("get", "%s/%s/documents/%s/history" % (B, w.p1.id, d.id), None),
        ("get", "%s/%s/dashboard" % (B, w.p1.id), None),
        ("post", "%s/%s/documents/%s/request-review" % (B, w.p1.id, d.id), {"reviewer_id": w.rev1.id}),
        ("post", "%s/%s/documents/%s/approve" % (B, w.p1.id, d.id), {}),
        ("post", "%s/%s/documents/%s/reject" % (B, w.p1.id, d.id), {"reason": "x"}),
    ]


@pytest.mark.parametrize("idx", range(7))
@pytest.mark.parametrize("who", ["outsider"])
def test_non_member_gets_404_everywhere(world, idx, who):
    w = world
    d = w.in_review(_d(w))
    method, path, body = _outsider_calls(w, d)[idx]
    api = w.login(getattr(w, who))
    r = api.get(path) if method == "get" else api.post(path, body)
    assert r.status_code == 404, path
    assert "detail" in r.json()


def test_outsider_request_does_not_change_anything(world):
    w = world
    d = w.in_review(_d(w))
    w.login(w.outsider).approve(w.p1, d)
    w.login(w.outsider).reject(w.p1, d, "x")
    assert w.login(w.author).doc(w.p1, d)["status"] == "in_review"
    assert len(w.login(w.author).history(w.p1, d)) == 1


def test_outsider_gets_404_not_403_even_for_author_only_action(world):
    w = world
    d = _d(w)
    r = w.login(w.outsider).request_review(w.p1, d, w.rev1)
    assert r.status_code == 404


def test_document_of_other_project_is_404_through_my_project(world):
    w = world
    d1 = _d(w)
    d2 = w.mkdoc(w.p2, w.author, "Beta doc")
    a = w.login(w.author)  # member of both projects
    assert a.get("%s/%s/documents/%s" % (B, w.p2.id, d1.id)).status_code == 404
    assert a.get("%s/%s/documents/%s/history" % (B, w.p2.id, d1.id)).status_code == 404
    assert a.request_review(w.p2, d1, w.rev_p2).status_code == 404
    assert a.request_review(w.p1, d2, w.rev1).status_code == 404
    assert a.doc(w.p1, d1)["status"] == "draft"
    assert a.doc(w.p2, d2)["status"] == "draft"


def test_reviewer_of_project_one_cannot_decide_in_project_two(world):
    w = world
    d = w.in_review(w.mkdoc(w.p2, w.author, "Beta doc"), reviewer=w.rev_p2, project=w.p2)
    assert w.login(w.rev1).approve(w.p2, d).status_code == 404
    assert w.login(w.rev_p2).approve(w.p2, d).status_code == 200


@pytest.mark.parametrize("pid_doc", ["listing", "detail", "history", "dashboard"])
def test_unknown_project_or_document_is_404(world, pid_doc):
    w = world
    d = _d(w)
    api = w.login(w.author)
    paths = {
        "listing": "%s/999999/documents" % B,
        "detail": "%s/%s/documents/999999" % (B, w.p1.id),
        "history": "%s/%s/documents/999999/history" % (B, w.p1.id),
        "dashboard": "%s/999999/dashboard" % B,
    }
    assert api.get(paths[pid_doc]).status_code == 404
    assert d  # keep fixture used


def test_unknown_document_actions_are_404(world):
    w = world
    api = w.login(w.author)
    for action, body in (("request-review", {"reviewer_id": w.rev1.id}), ("approve", {}), ("reject", {"reason": "x"})):
        assert api.post("%s/%s/documents/999999/%s" % (B, w.p1.id, action), body).status_code == 404


# ---- authentication -----------------------------------------------------------
def test_unauthenticated_requests_are_401(world):
    w = world
    d = w.in_review(_d(w))
    anon = w.anon()
    for method, path, body in _outsider_calls(w, d):
        r = anon.get(path) if method == "get" else anon.post(path, body)
        assert r.status_code == 401, path


def test_401_before_404_for_unknown_project(world):
    w = world
    assert w.anon().get("%s/999999/documents" % B).status_code == 401
    assert w.anon().get("%s/999999/dashboard" % B).status_code == 401


def test_404_takes_precedence_over_403(world):
    w = world
    d = _d(w)
    # an outsider is neither author nor reviewer, but must see 404 and not 403
    assert w.login(w.outsider).approve(w.p1, d).status_code == 404
    # a member who is not the author, on an unknown document: 404 rather than 403
    assert w.login(w.member).post("%s/%s/documents/999999/request-review" % (B, w.p1.id), {"reviewer_id": w.rev1.id}).status_code == 404


def test_user_without_any_membership_gets_404(world):
    w = world
    d = _d(w)
    n = w.login(w.nobody)
    assert n.listing(w.p1).status_code == 404
    assert n.get("%s/%s/documents/%s" % (B, w.p1.id, d.id)).status_code == 404
    assert n.approve(w.p1, d).status_code == 404
