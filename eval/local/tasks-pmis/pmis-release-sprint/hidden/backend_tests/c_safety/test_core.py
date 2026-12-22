"""Ticket C core behavior (10 points): action lifecycle, history, overdue, list, filters, summary."""
import datetime

import pytest

from conftest import day

ACTION_KEYS = {"id", "finding_id", "assignee", "due_date", "status", "completion_note", "completed_at",
               "overdue", "created_at", "updated_at"}


def parse_ts(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))


# ---------- create / reassign ----------

def test_put_creates_action_with_object_shape(w, alice):
    r = w.put(alice, 1, "bob", day(7))
    assert r.status_code == 200, r.content
    a = r.json()
    assert ACTION_KEYS <= set(a)
    assert a["finding_id"] == w.f[1].id
    assert a["assignee"] == {"id": w.uid("bob"), "username": "bob", "name": "Bob"}
    assert a["due_date"] == day(7)
    assert a["status"] == "open"
    assert a["completion_note"] == ""
    assert a["completed_at"] is None
    assert a["overdue"] is False
    assert isinstance(a["id"], int)
    assert parse_ts(a["created_at"]) and parse_ts(a["updated_at"])


def test_put_reassign_keeps_identity_and_changes_fields(w, alice):
    first = w.put(alice, 1, "bob", day(7)).json()
    r = w.put(alice, 1, "carol", day(14))
    assert r.status_code == 200
    a = r.json()
    assert a["id"] == first["id"]
    assert a["assignee"]["username"] == "carol"
    assert a["due_date"] == day(14)
    assert a["status"] == "open"
    rows = w.actions(alice).json()
    assert len(rows) == 1 and rows[0]["assignee"]["username"] == "carol" and rows[0]["due_date"] == day(14)


def test_reassign_in_progress_keeps_status(w, alice, bob):
    w.put(alice, 1, "bob", day(7))
    assert w.status(bob, 1, "in_progress").status_code == 200
    r = w.put(alice, 1, "carol", day(9))
    assert r.status_code == 200
    assert r.json()["status"] == "in_progress"
    assert w.action_of(alice, 1)["status"] == "in_progress"
    assert w.action_of(alice, 1)["completed_at"] is None


def test_put_invalid_body_is_400(w, alice):
    url = w.action_url(w.f[1].id)
    import json
    for body in ({}, {"assignee_id": w.uid("bob")}, {"due_date": day(1)},
                 {"assignee_id": "x", "due_date": day(1)},
                 {"assignee_id": w.uid("bob"), "due_date": "not-a-date"},
                 {"assignee_id": w.uid("bob"), "due_date": "2026-13-45"}):
        r = alice.put(url, json.dumps(body), content_type="application/json")
        assert r.status_code == 400, body
        assert "detail" in r.json()
    assert w.actions(alice).json() == []


# ---------- status transitions ----------

@pytest.mark.parametrize("path,final", [
    (["in_progress"], "in_progress"),
    (["in_progress", "done"], "done"),
    (["done"], "done"),
])
def test_allowed_transitions(w, alice, bob, path, final):
    w.put(alice, 1, "bob", day(5))
    for s in path:
        r = w.status(bob, 1, s, note="finished work" if s == "done" else "")
        assert r.status_code == 200, (s, r.content)
    a = w.action_of(alice, 1)
    assert a["status"] == final


FORBIDDEN = [
    ([], "open"),
    (["in_progress"], "in_progress"),
    (["in_progress"], "open"),
    (["done"], "done"),
    (["done"], "in_progress"),
    (["done"], "open"),
    (["in_progress", "done"], "in_progress"),
    (["in_progress", "done"], "done"),
]


@pytest.mark.parametrize("setup,target", FORBIDDEN)
def test_forbidden_transitions_are_409_and_change_nothing(w, alice, bob, setup, target):
    w.put(alice, 1, "bob", day(5))
    for s in setup:
        assert w.status(bob, 1, s, note="n1").status_code == 200
    before = w.action_of(alice, 1)
    hist_before = w.history(alice, 1).json()
    r = w.status(bob, 1, target, note="again")
    if target == "open":
        assert r.status_code in (400, 409)  # 'open' is not a request value; either rejection leaves state alone
    else:
        assert r.status_code == 409, r.content
        assert "detail" in r.json()
    assert w.action_of(alice, 1) == before
    assert w.history(alice, 1).json() == hist_before


def test_done_requires_non_blank_note(w, alice, bob):
    w.put(alice, 1, "bob", day(5))
    import json
    for note in ("", "   ", "\n\t "):
        r = w.status(bob, 1, "done", note=note)
        assert r.status_code == 400, repr(note)
    r = bob.post(w.action_url(w.f[1].id) + "/status", json.dumps({"status": "done"}), content_type="application/json")
    assert r.status_code == 400
    r = bob.post(w.action_url(w.f[1].id) + "/status", json.dumps({"status": "bogus", "note": "x"}), content_type="application/json")
    assert r.status_code == 400
    a = w.action_of(alice, 1)
    assert a["status"] == "open" and a["completion_note"] == "" and a["completed_at"] is None
    assert len(w.history(alice, 1).json()) == 1


def test_blank_note_on_in_progress_in_progress_is_allowed(w, alice, bob):
    w.put(alice, 1, "bob", day(5))
    assert w.status(bob, 1, "in_progress", note="").status_code == 200


def test_done_sets_completion_fields(w, alice, bob):
    w.put(alice, 1, "bob", day(5))
    assert w.status(bob, 1, "in_progress", note="working on it").status_code == 200
    mid = w.action_of(alice, 1)
    assert mid["completion_note"] == "" and mid["completed_at"] is None
    before = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=2)
    assert w.status(bob, 1, "done", note="Guardrail installed").status_code == 200
    a = w.action_of(alice, 1)
    assert a["status"] == "done"
    assert a["completion_note"] == "Guardrail installed"
    done_at = parse_ts(a["completed_at"])
    assert before <= done_at <= datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=2)


def test_finished_action_cannot_be_reassigned(w, alice, bob):
    w.put(alice, 1, "bob", day(5))
    w.status(bob, 1, "done", note="done it")
    before = w.action_of(alice, 1)
    r = w.put(alice, 1, "carol", day(30))
    assert r.status_code == 409 and "detail" in r.json()
    assert w.action_of(alice, 1) == before


# ---------- history ----------

def test_history_content_per_rule(w, alice, bob):
    w.put(alice, 1, "bob", day(5))
    w.status(bob, 1, "in_progress", note="started")
    w.put(alice, 1, "carol", day(12))
    w.status(alice, 1, "done", note="closed by manager")
    h = w.history(bob, 1)
    assert h.status_code == 200
    rows = h.json()
    assert [r["id"] for r in rows] == sorted(r["id"] for r in rows)
    assert len(rows) == 4
    for r in rows:
        assert {"id", "actor", "from_status", "to_status", "note", "created_at"} <= set(r)
        parse_ts(r["created_at"])
    assert (rows[0]["from_status"], rows[0]["to_status"], rows[0]["note"]) == (None, "open", "")
    assert rows[0]["actor"] == {"id": w.uid("alice"), "username": "alice", "name": "Alice"}
    assert (rows[1]["from_status"], rows[1]["to_status"], rows[1]["note"]) == ("open", "in_progress", "started")
    assert rows[1]["actor"]["username"] == "bob"
    assert (rows[2]["from_status"], rows[2]["to_status"]) == ("in_progress", "in_progress")
    assert rows[2]["note"] == f"reassigned to carol due {day(12)}"
    assert rows[2]["actor"]["username"] == "alice"
    assert (rows[3]["from_status"], rows[3]["to_status"], rows[3]["note"]) == ("in_progress", "done", "closed by manager")
    assert rows[3]["actor"]["username"] == "alice"


def test_history_reassign_while_open_uses_open_both_sides(w, alice):
    w.put(alice, 1, "bob", day(5))
    w.put(alice, 1, "dave", day(6))
    rows = w.history(alice, 1).json()
    assert len(rows) == 2
    assert (rows[1]["from_status"], rows[1]["to_status"]) == ("open", "open")
    assert rows[1]["note"] == f"reassigned to dave due {day(6)}"


def test_history_empty_for_finding_without_action(w, alice):
    r = w.history(alice, 1)
    assert r.status_code == 200 and r.json() == []


# ---------- overdue ----------

def test_overdue_flag_by_due_date(w, alice, bob):
    w.put(alice, 1, "bob", day(-1))
    w.put(alice, 2, "bob", day(0))
    w.put(alice, 3, "bob", day(1))
    w.put(alice, 4, "bob", day(-10))
    w.status(bob, 4, "done", note="late but done")
    w.put(alice, 5, "bob", day(-3))
    w.status(bob, 5, "in_progress")
    assert w.action_of(alice, 1)["overdue"] is True
    assert w.action_of(alice, 2)["overdue"] is False
    assert w.action_of(alice, 3)["overdue"] is False
    assert w.action_of(alice, 4)["overdue"] is False
    assert w.action_of(alice, 5)["overdue"] is True
    assert w.put(alice, 1, "bob", day(-1)).json()["overdue"] is True


def test_reassigning_overdue_to_future_clears_overdue(w, alice):
    w.put(alice, 1, "bob", day(-4))
    assert w.action_of(alice, 1)["overdue"] is True
    w.put(alice, 1, "bob", day(4))
    assert w.action_of(alice, 1)["overdue"] is False


# ---------- list ----------

def seed_mixed(w, alice, bob, carol):
    """f1 bob open past; f2 carol in_progress past; f3 bob done past; f4 carol open future; f5 dave open today."""
    w.put(alice, 1, "bob", day(-3))
    w.put(alice, 2, "carol", day(-2))
    w.status(carol, 2, "in_progress")
    w.put(alice, 3, "bob", day(-5))
    w.status(bob, 3, "done", note="fixed")
    w.put(alice, 4, "carol", day(10))
    w.put(alice, 5, "dave", day(0))


def test_list_shape_and_empty(w, alice):
    assert w.actions(alice).json() == []
    w.put(alice, 1, "bob", day(3))
    rows = w.actions(alice).json()
    assert len(rows) == 1
    a = rows[0]
    assert ACTION_KEYS <= set(a)
    assert a["finding"] == {"id": w.f[1].id, "number": "FND-0001", "description": "Exposed Rebar near gate", "severity": "medium"}


def test_list_order_due_then_id(w, alice):
    w.put(alice, 4, "bob", day(5))
    w.put(alice, 1, "bob", day(5))
    w.put(alice, 2, "bob", day(-2))
    w.put(alice, 3, "bob", day(5))
    w.put(alice, 5, "bob", day(1))
    rows = w.actions(alice).json()
    got = [(r["due_date"], r["finding_id"]) for r in rows]
    # ids ascend in creation order within equal due dates (f4 created before f1, f3)
    assert [r["finding_id"] for r in rows] == [w.f[2].id, w.f[5].id, w.f[4].id, w.f[1].id, w.f[3].id]
    assert [d for d, _ in got] == sorted(d for d, _ in got)
    # reassigning does not change the action id, so the order is stable
    w.put(alice, 3, "bob", day(5))
    assert [r["finding_id"] for r in w.actions(alice).json()] == [w.f[2].id, w.f[5].id, w.f[4].id, w.f[1].id, w.f[3].id]


def test_filter_status(w, alice, bob, carol):
    seed_mixed(w, alice, bob, carol)
    ids = lambda **p: sorted(r["finding_id"] for r in w.actions(alice, **p).json())  # noqa: E731
    F = lambda *n: sorted(w.f[i].id for i in n)  # noqa: E731
    assert ids(status="open") == F(1, 4, 5)
    assert ids(status="in_progress") == F(2)
    assert ids(status="done") == F(3)
    assert len(ids()) == 5


def test_filter_assignee(w, alice, bob, carol):
    seed_mixed(w, alice, bob, carol)
    ids = lambda **p: sorted(r["finding_id"] for r in w.actions(alice, **p).json())  # noqa: E731
    F = lambda *n: sorted(w.f[i].id for i in n)  # noqa: E731
    assert ids(assignee_id=w.uid("bob")) == F(1, 3)
    assert ids(assignee_id=w.uid("carol")) == F(2, 4)
    assert ids(assignee_id=w.uid("dave")) == F(5)
    assert ids(assignee_id=w.uid("alice")) == []


def test_filter_overdue(w, alice, bob, carol):
    seed_mixed(w, alice, bob, carol)
    ids = lambda **p: sorted(r["finding_id"] for r in w.actions(alice, **p).json())  # noqa: E731
    F = lambda *n: sorted(w.f[i].id for i in n)  # noqa: E731
    assert ids(overdue="true") == F(1, 2)
    assert all(r["overdue"] for r in w.actions(alice, overdue="true").json())


def test_filter_q_case_insensitive_and_trimmed(w, alice, bob, carol):
    seed_mixed(w, alice, bob, carol)
    ids = lambda **p: sorted(r["finding_id"] for r in w.actions(alice, **p).json())  # noqa: E731
    assert ids(q="REBAR") == [w.f[1].id]
    assert ids(q="rebar") == [w.f[1].id]
    assert ids(q="guard") == [w.f[2].id]
    assert ids(q="%20%20Guardrail%20%20") == [w.f[2].id]
    assert ids(q="drums%20") == [w.f[3].id]
    assert ids(q="level%203") == [w.f[2].id]
    assert ids(q="zzz-no-match") == []
    # description of an action-less finding is not returned either
    assert ids(q="Finding%206") == []


def test_filters_combine(w, alice, bob, carol):
    seed_mixed(w, alice, bob, carol)
    ids = lambda **p: sorted(r["finding_id"] for r in w.actions(alice, **p).json())  # noqa: E731
    F = lambda *n: sorted(w.f[i].id for i in n)  # noqa: E731
    assert ids(status="open", assignee_id=w.uid("bob")) == F(1)
    assert ids(status="open", overdue="true") == F(1)
    assert ids(overdue="true", assignee_id=w.uid("carol")) == F(2)
    assert ids(status="done", overdue="true") == []
    assert ids(status="open", assignee_id=w.uid("carol"), q="chemical") == []
    assert ids(assignee_id=w.uid("bob"), q="rebar", overdue="true", status="open") == F(1)


def test_filter_invalid_values_are_400(w, alice):
    w.put(alice, 1, "bob", day(3))
    assert w.actions(alice, status="finished").status_code == 400
    assert w.actions(alice, status="").status_code in (400, 200)  # empty is not specified; must not crash
    assert w.actions(alice, assignee_id="abc").status_code == 400
    assert w.actions(alice, status="finished").json().get("detail")


# ---------- summary ----------

def test_summary_empty(w, alice):
    s = w.summary(alice).json()
    assert s == {"total": 0, "open": 0, "in_progress": 0, "done": 0, "overdue": 0, "by_assignee": []}


def test_summary_counts_and_by_assignee_order(w, alice, bob, carol):
    seed_mixed(w, alice, bob, carol)
    s = w.summary(alice).json()
    assert {k: s[k] for k in ("total", "open", "in_progress", "done", "overdue")} == {
        "total": 5, "open": 3, "in_progress": 1, "done": 1, "overdue": 2}
    assert s["by_assignee"] == [
        {"assignee_id": w.uid("bob"), "username": "bob", "total": 2, "overdue": 1},
        {"assignee_id": w.uid("carol"), "username": "carol", "total": 2, "overdue": 1},
        {"assignee_id": w.uid("dave"), "username": "dave", "total": 1, "overdue": 0},
    ]


def test_summary_by_assignee_sorted_by_username_not_id(w, alice):
    # dave has the highest id of the Apollo members, assign him first
    w.put(alice, 1, "dave", day(1))
    w.put(alice, 2, "carol", day(1))
    w.put(alice, 3, "bob", day(1))
    w.put(alice, 4, "alice", day(1))
    names = [a["username"] for a in w.summary(alice).json()["by_assignee"]]
    assert names == ["alice", "bob", "carol", "dave"]


def test_summary_updates_after_changes(w, alice, bob):
    w.put(alice, 1, "bob", day(-1))
    assert w.summary(alice).json()["overdue"] == 1
    w.status(bob, 1, "done", note="ok")
    s = w.summary(alice).json()
    assert (s["total"], s["open"], s["done"], s["overdue"]) == (1, 0, 1, 0)
    assert s["by_assignee"] == [{"assignee_id": w.uid("bob"), "username": "bob", "total": 1, "overdue": 0}]
    w.put(alice, 2, "carol", day(-1))
    w.put(alice, 2, "bob", day(-1))  # reassign moves the count
    s = w.summary(alice).json()
    assert s["by_assignee"] == [{"assignee_id": w.uid("bob"), "username": "bob", "total": 2, "overdue": 1}]
