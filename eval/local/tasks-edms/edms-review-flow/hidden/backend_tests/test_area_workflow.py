"""Area 1: review and state transitions (25 pts)."""
import pytest


def _doc(w):
    return w.mkdoc(w.p1, w.author, "Workflow doc")


def test_new_document_is_draft_without_reviewer(world):
    w = world
    d = _doc(w)
    j = w.login(w.author).doc(w.p1, d)
    assert j["status"] == "draft"
    assert j["reviewer"] is None


def test_request_review_moves_draft_to_in_review(world):
    w = world
    d = _doc(w)
    r = w.login(w.author).request_review(w.p1, d, w.rev1)
    assert r.status_code == 200
    j = r.json()
    assert j["id"] == d.id and j["status"] == "in_review"
    assert j["reviewer"]["id"] == w.rev1.id
    assert j["reviewer"]["username"] == "rev1"


def test_request_review_persists_in_detail_and_list(world):
    w = world
    d = _doc(w)
    api = w.login(w.author)
    api.request_review(w.p1, d, w.rev1)
    assert api.doc(w.p1, d)["status"] == "in_review"
    assert api.doc(w.p1, d)["reviewer"]["id"] == w.rev1.id
    row = [x for x in api.listing(w.p1).json() if x["id"] == d.id][0]
    assert row["status"] == "in_review" and row["reviewer"]["id"] == w.rev1.id


def test_assigned_reviewer_approves_with_comment(world):
    w = world
    d = w.in_review(_doc(w))
    r = w.login(w.rev1).approve(w.p1, d, "looks good")
    assert r.status_code == 200
    assert r.json()["status"] == "approved"
    assert r.json()["reviewer"]["id"] == w.rev1.id  # reviewer stays after approval


def test_approve_without_comment_is_allowed(world):
    w = world
    d = w.in_review(_doc(w))
    r = w.login(w.rev1).post("/api/projects/%s/documents/%s/approve" % (w.p1.id, d.id), {})
    assert r.status_code == 200 and r.json()["status"] == "approved"


def test_assigned_reviewer_rejects_with_reason(world):
    w = world
    d = w.in_review(_doc(w))
    r = w.login(w.rev1).reject(w.p1, d, "missing section 3")
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "rejected"
    assert j["reviewer"]["id"] == w.rev1.id  # reviewer stays after rejection
    assert w.login(w.author).doc(w.p1, d)["status"] == "rejected"


def test_author_can_rerequest_after_rejection_same_reviewer(world):
    w = world
    d = w.rejected(_doc(w))
    r = w.login(w.author).request_review(w.p1, d, w.rev1)
    assert r.status_code == 200 and r.json()["status"] == "in_review"
    assert r.json()["reviewer"]["id"] == w.rev1.id


def test_rerequest_after_rejection_with_other_reviewer(world):
    w = world
    d = w.rejected(_doc(w), reviewer=w.rev1)
    r = w.login(w.author).request_review(w.p1, d, w.rev2)
    assert r.status_code == 200
    assert r.json()["status"] == "in_review" and r.json()["reviewer"]["id"] == w.rev2.id
    assert w.login(w.rev2).approve(w.p1, d).status_code == 200


def test_full_cycle_reject_then_approve(world):
    w = world
    d = _doc(w)
    a = w.login(w.author)
    rv = w.login(w.rev1)
    assert a.request_review(w.p1, d, w.rev1).status_code == 200
    assert rv.reject(w.p1, d, "fix typos").status_code == 200
    assert a.request_review(w.p1, d, w.rev1).status_code == 200
    r = rv.approve(w.p1, d, "fine now")
    assert r.status_code == 200 and r.json()["status"] == "approved"


def test_duplicate_request_while_in_review_is_409(world):
    w = world
    d = w.in_review(_doc(w))
    r = w.login(w.author).request_review(w.p1, d, w.rev1)
    assert r.status_code == 409
    assert "detail" in r.json()
    assert w.login(w.author).doc(w.p1, d)["status"] == "in_review"


def test_duplicate_request_with_other_reviewer_is_409_and_keeps_reviewer(world):
    w = world
    d = w.in_review(_doc(w), reviewer=w.rev1)
    assert w.login(w.author).request_review(w.p1, d, w.rev2).status_code == 409
    assert w.login(w.author).doc(w.p1, d)["reviewer"]["id"] == w.rev1.id


def test_second_approve_is_409(world):
    w = world
    d = w.approved(_doc(w))
    r = w.login(w.rev1).approve(w.p1, d)
    assert r.status_code == 409 and "detail" in r.json()
    assert w.login(w.rev1).doc(w.p1, d)["status"] == "approved"


def test_reject_after_approval_is_409(world):
    w = world
    d = w.approved(_doc(w))
    assert w.login(w.rev1).reject(w.p1, d, "changed my mind").status_code == 409
    assert w.login(w.rev1).doc(w.p1, d)["status"] == "approved"


def test_request_review_on_approved_is_409(world):
    w = world
    d = w.approved(_doc(w))
    assert w.login(w.author).request_review(w.p1, d, w.rev2).status_code == 409


def test_approve_or_reject_rejected_document_is_409(world):
    w = world
    d = w.rejected(_doc(w))
    rv = w.login(w.rev1)  # still the assigned reviewer
    assert rv.approve(w.p1, d).status_code == 409
    assert rv.reject(w.p1, d, "again").status_code == 409
    assert w.login(w.author).doc(w.p1, d)["status"] == "rejected"


def test_reject_twice_is_409(world):
    w = world
    d = w.in_review(_doc(w))
    rv = w.login(w.rev1)
    assert rv.reject(w.p1, d, "no").status_code == 200
    assert rv.reject(w.p1, d, "no again").status_code == 409


@pytest.mark.parametrize("reason", ["", "   ", "\n\t "])
def test_reject_requires_non_blank_reason(world, reason):
    w = world
    d = w.in_review(_doc(w))
    r = w.login(w.rev1).reject(w.p1, d, reason)
    assert r.status_code == 400
    assert w.login(w.rev1).doc(w.p1, d)["status"] == "in_review"


def test_reject_without_reason_key_is_400(world):
    w = world
    d = w.in_review(_doc(w))
    r = w.login(w.rev1).post("/api/projects/%s/documents/%s/reject" % (w.p1.id, d.id), {})
    assert r.status_code == 400
    assert w.login(w.rev1).doc(w.p1, d)["status"] == "in_review"


def test_updated_at_changes_on_every_status_change(world):
    w = world
    d = _doc(w)
    old = w.now - w.delta(days=3)
    w.set_updated(d, old)
    a = w.login(w.author)
    assert a.doc(w.p1, d)["updated_at"].startswith(old.strftime("%Y-%m-%d"))
    a.request_review(w.p1, d, w.rev1)
    t1 = a.doc(w.p1, d)["updated_at"]
    assert not t1.startswith(old.strftime("%Y-%m-%d"))
    w.set_updated(d, old)
    w.login(w.rev1).reject(w.p1, d, "x")
    assert not a.doc(w.p1, d)["updated_at"].startswith(old.strftime("%Y-%m-%d"))
    w.set_updated(d, old)
    a.request_review(w.p1, d, w.rev1)
    w.set_updated(d, old)
    w.login(w.rev1).approve(w.p1, d)
    assert not a.doc(w.p1, d)["updated_at"].startswith(old.strftime("%Y-%m-%d"))


def test_failed_requests_do_not_change_document(world):
    w = world
    d = w.in_review(_doc(w), reviewer=w.rev1)
    before = w.login(w.author).doc(w.p1, d)
    w.login(w.author).request_review(w.p1, d, w.rev2)  # 409
    w.login(w.rev2).approve(w.p1, d)  # 403
    w.login(w.rev1).reject(w.p1, d, " ")  # 400
    after = w.login(w.author).doc(w.p1, d)
    assert after == before
