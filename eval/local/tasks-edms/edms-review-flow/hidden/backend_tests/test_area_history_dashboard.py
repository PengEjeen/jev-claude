"""Area 4: review history and project dashboard (15 pts)."""
import pytest
from django.db import connection

B = "/api/projects"
KEYS = {"id", "document_id", "actor", "from_status", "to_status", "reason", "created_at"}


def _d(w, title="Hist doc", project=None, author=None):
    return w.mkdoc(project or w.p1, author or w.author, title)


# ---- history ------------------------------------------------------------------
def test_new_document_has_empty_history(world):
    w = world
    r = w.login(w.author).get("%s/%s/documents/%s/history" % (B, w.p1.id, _d(w).id))
    assert r.status_code == 200 and r.json() == []


def test_request_review_writes_history_row(world):
    w = world
    d = _d(w)
    w.login(w.author).request_review(w.p1, d, w.rev1)
    h = w.login(w.author).history(w.p1, d)
    assert len(h) == 1
    row = h[0]
    assert set(row) >= KEYS
    assert row["document_id"] == d.id
    assert row["actor"]["id"] == w.author.id and row["actor"]["username"] == "author"
    assert row["from_status"] == "draft" and row["to_status"] == "in_review"
    assert row["reason"] == ""
    assert isinstance(row["created_at"], str) and "T" in row["created_at"]


def test_approve_records_comment_as_reason(world):
    w = world
    d = w.in_review(_d(w))
    w.login(w.rev1).approve(w.p1, d, "all good")
    last = w.login(w.author).history(w.p1, d)[-1]
    assert last["actor"]["id"] == w.rev1.id
    assert (last["from_status"], last["to_status"], last["reason"]) == ("in_review", "approved", "all good")


def test_approve_without_comment_has_empty_reason(world):
    w = world
    d = w.in_review(_d(w))
    w.login(w.rev1).approve(w.p1, d)
    assert w.login(w.author).history(w.p1, d)[-1]["reason"] == ""


def test_reject_records_trimmed_reason(world):
    w = world
    d = w.in_review(_d(w))
    w.login(w.rev1).reject(w.p1, d, "   too vague \n")
    last = w.login(w.author).history(w.p1, d)[-1]
    assert (last["from_status"], last["to_status"], last["reason"]) == ("in_review", "rejected", "too vague")
    assert last["actor"]["id"] == w.rev1.id


def test_history_of_full_cycle_is_ordered_by_id_and_consistent(world):
    w = world
    d = _d(w)
    a, rv = w.login(w.author), w.login(w.rev1)
    a.request_review(w.p1, d, w.rev1)
    rv.reject(w.p1, d, "first round")
    a.request_review(w.p1, d, w.rev1)
    rv.approve(w.p1, d, "second round")
    h = a.history(w.p1, d)
    assert [x["id"] for x in h] == sorted(x["id"] for x in h) and len(h) == 4
    assert [(x["from_status"], x["to_status"]) for x in h] == [("draft", "in_review"), ("in_review", "rejected"),
                                                              ("rejected", "in_review"), ("in_review", "approved")]
    assert [x["reason"] for x in h] == ["", "first round", "", "second round"]
    assert [x["actor"]["id"] for x in h] == [w.author.id, w.rev1.id, w.author.id, w.rev1.id]
    assert h[-1]["to_status"] == a.doc(w.p1, d)["status"]


def test_failed_requests_leave_no_history(world):
    w = world
    d = _d(w)
    a = w.login(w.author)
    a.request_review(w.p1, d, w.member)  # 400 invalid reviewer
    w.login(w.member).request_review(w.p1, d, w.rev1)  # 403
    assert a.history(w.p1, d) == []
    a.request_review(w.p1, d, w.rev1)
    a.request_review(w.p1, d, w.rev1)  # 409 duplicate
    w.login(w.rev2).approve(w.p1, d)  # 403
    w.login(w.rev1).reject(w.p1, d, " ")  # 400
    assert len(a.history(w.p1, d)) == 1
    w.login(w.rev1).approve(w.p1, d)
    w.login(w.rev1).approve(w.p1, d)  # 409
    w.login(w.rev1).reject(w.p1, d, "late")  # 409
    assert len(a.history(w.p1, d)) == 2


def test_history_is_per_document(world):
    w = world
    d1, d2 = _d(w, "one"), _d(w, "two")
    w.in_review(d1)
    assert len(w.login(w.author).history(w.p1, d2)) == 0
    assert [x["document_id"] for x in w.login(w.author).history(w.p1, d1)] == [d1.id]


def test_history_of_other_project_is_not_reachable(world):
    w = world
    d2 = w.in_review(_d(w, "beta", project=w.p2), reviewer=w.rev_p2, project=w.p2)
    assert w.login(w.rev1).get("%s/%s/documents/%s/history" % (B, w.p1.id, d2.id)).status_code == 404
    assert w.login(w.rev1).get("%s/%s/documents/%s/history" % (B, w.p2.id, d2.id)).status_code == 404


@pytest.mark.parametrize("action", ["request", "approve", "reject"])
def test_status_and_history_stay_consistent_when_history_write_fails(world, action):
    """Atomicity: if the only INSERT of the operation (the history row) fails, the status must not change."""
    w = world
    d = _d(w)
    if action != "request":
        w.in_review(d)
    author_api, rev_api = w.login(w.author), w.login(w.rev1)
    before_status = author_api.doc(w.p1, d)["status"]
    before_hist = len(author_api.history(w.p1, d))

    def boom(execute, sql, params, many, context):
        if sql.lstrip().upper().startswith("INSERT"):
            raise RuntimeError("simulated failure")
        return execute(sql, params, many, context)

    with connection.execute_wrapper(boom):
        if action == "request":
            r = author_api.request_review(w.p1, d, w.rev1)
        elif action == "approve":
            r = rev_api.approve(w.p1, d, "ok")
        else:
            r = rev_api.reject(w.p1, d, "bad")
    assert r.status_code >= 500
    assert author_api.doc(w.p1, d)["status"] == before_status
    assert len(author_api.history(w.p1, d)) == before_hist


def test_every_successful_change_has_exactly_one_matching_history_row(world):
    w = world
    d = _d(w)
    a, rv = w.login(w.author), w.login(w.rev2)
    steps = [(a.request_review, (w.p1, d, w.rev2), "in_review"), (rv.reject, (w.p1, d, "r"), "rejected"),
             (a.request_review, (w.p1, d, w.rev2), "in_review"), (rv.approve, (w.p1, d), "approved")]
    for n, (fn, args, expect) in enumerate(steps, 1):
        assert fn(*args).status_code == 200
        h = a.history(w.p1, d)
        assert len(h) == n and h[-1]["to_status"] == expect == a.doc(w.p1, d)["status"]


# ---- dashboard ------------------------------------------------------------------
KEYS_D = {"total", "draft", "in_review", "approved", "rejected", "awaiting_my_review"}


def test_dashboard_empty_project(world):
    w = world
    assert w.login(w.author).dashboard(w.p1) == {k: 0 for k in KEYS_D}


def test_dashboard_counts_all_states(world):
    w = world
    for i in range(3):
        _d(w, "draft %d" % i)
    for i in range(2):
        w.in_review(_d(w, "rv %d" % i), reviewer=w.rev1)
    w.in_review(_d(w, "rv other"), reviewer=w.rev2)
    w.approved(_d(w, "ok"), reviewer=w.rev1)
    w.rejected(_d(w, "no 1"), reviewer=w.rev2)
    w.rejected(_d(w, "no 2"), reviewer=w.rev2)
    j = w.login(w.author).dashboard(w.p1)
    assert set(j) >= KEYS_D
    assert (j["total"], j["draft"], j["in_review"], j["approved"], j["rejected"]) == (9, 3, 3, 1, 2)
    assert all(type(j[k]) is int for k in KEYS_D)


def test_dashboard_awaiting_my_review_is_per_user(world):
    w = world
    w.in_review(_d(w, "a"), reviewer=w.rev1)
    w.in_review(_d(w, "b"), reviewer=w.rev1)
    w.in_review(_d(w, "c"), reviewer=w.rev2)
    w.approved(_d(w, "d"), reviewer=w.rev1)
    w.rejected(_d(w, "e"), reviewer=w.rev1)
    assert w.login(w.rev1).dashboard(w.p1)["awaiting_my_review"] == 2
    assert w.login(w.rev2).dashboard(w.p1)["awaiting_my_review"] == 1
    assert w.login(w.author).dashboard(w.p1)["awaiting_my_review"] == 0
    assert w.login(w.member).dashboard(w.p1)["awaiting_my_review"] == 0
    assert w.login(w.rev1).dashboard(w.p1)["in_review"] == 3  # in_review itself is not per user


def test_dashboard_updates_after_transitions(world):
    w = world
    d = _d(w)
    a, rv = w.login(w.author), w.login(w.rev1)
    assert a.dashboard(w.p1)["draft"] == 1
    a.request_review(w.p1, d, w.rev1)
    j = rv.dashboard(w.p1)
    assert (j["draft"], j["in_review"], j["awaiting_my_review"], j["total"]) == (0, 1, 1, 1)
    rv.reject(w.p1, d, "x")
    j = rv.dashboard(w.p1)
    assert (j["in_review"], j["rejected"], j["awaiting_my_review"]) == (0, 1, 0)
    a.request_review(w.p1, d, w.rev2)
    assert rv.dashboard(w.p1)["awaiting_my_review"] == 0
    assert w.login(w.rev2).dashboard(w.p1)["awaiting_my_review"] == 1
    w.login(w.rev2).approve(w.p1, d)
    j = a.dashboard(w.p1)
    assert (j["approved"], j["rejected"], j["in_review"], j["total"]) == (1, 0, 0, 1)


def test_dashboard_is_isolated_between_projects(world):
    w = world
    w.in_review(_d(w, "a1"), reviewer=w.rev1)
    _d(w, "a2")
    b1 = w.in_review(_d(w, "b1", project=w.p2), reviewer=w.rev_p2, project=w.p2)
    w.approved(_d(w, "b2", project=w.p2), reviewer=w.rev_p2, project=w.p2)
    _d(w, "b3", project=w.p2)
    a = w.login(w.author)  # member of both
    j1, j2 = a.dashboard(w.p1), a.dashboard(w.p2)
    assert (j1["total"], j1["draft"], j1["in_review"], j1["approved"]) == (2, 1, 1, 0)
    assert (j2["total"], j2["draft"], j2["in_review"], j2["approved"]) == (3, 1, 1, 1)
    assert w.login(w.rev1).dashboard(w.p1)["awaiting_my_review"] == 1
    assert w.login(w.rev_p2).dashboard(w.p2)["awaiting_my_review"] == 1
    w.login(w.rev_p2).reject(w.p2, b1, "no")
    assert a.dashboard(w.p1)["total"] == 2 and a.dashboard(w.p1)["rejected"] == 0


def test_dashboard_matches_list_totals(world):
    w = world
    w.in_review(_d(w, "x"), reviewer=w.rev1)
    w.approved(_d(w, "y"), reviewer=w.rev2)
    _d(w, "z")
    a = w.login(w.author)
    j = a.dashboard(w.p1)
    assert a.listing(w.p1)["X-Total-Count"] == str(j["total"])
    for s in ("draft", "in_review", "approved", "rejected"):
        assert a.listing(w.p1, status=s)["X-Total-Count"] == str(j[s])
    assert w.login(w.rev1).listing(w.p1, awaiting_my_review="true")["X-Total-Count"] == "1"
