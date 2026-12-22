"""Ticket C data integrity (5 points): consistency, isolation, no leakage."""
import itertools

from conftest import day


def snapshot(w, c, pid=None):
    return w.actions(c, pid).json()


def test_summary_matches_list_for_same_data(w, alice, bob, carol):
    w.put(alice, 1, "bob", day(-2))
    w.put(alice, 2, "carol", day(-1))
    w.put(alice, 3, "dave", day(0))
    w.put(alice, 4, "bob", day(6))
    w.put(alice, 5, "carol", day(-9))
    w.status(bob, 1, "in_progress")
    w.status(carol, 5, "done", note="ok")
    w.status(bob, 4, "done", note="ok")
    rows = snapshot(w, alice)
    s = w.summary(alice).json()
    assert s["total"] == len(rows) == 5
    for st in ("open", "in_progress", "done"):
        assert s[st] == len([r for r in rows if r["status"] == st])
    assert s["total"] == s["open"] + s["in_progress"] + s["done"]
    assert s["overdue"] == len([r for r in rows if r["overdue"]]) == len(w.actions(alice, overdue="true").json())
    by = {b["assignee_id"]: b for b in s["by_assignee"]}
    for uid in {r["assignee"]["id"] for r in rows}:
        mine = [r for r in rows if r["assignee"]["id"] == uid]
        assert by[uid]["total"] == len(mine)
        assert by[uid]["overdue"] == len([r for r in mine if r["overdue"]])
        assert by[uid]["total"] == len(w.actions(alice, assignee_id=uid).json())
    assert sum(b["total"] for b in s["by_assignee"]) == s["total"]
    assert sum(b["overdue"] for b in s["by_assignee"]) == s["overdue"]
    for st in ("open", "in_progress", "done"):
        assert len(w.actions(alice, status=st).json()) == s[st]


def test_history_count_equals_changes_made(w, alice, bob):
    changes = 0
    w.put(alice, 1, "bob", day(3)); changes += 1                    # create
    w.put(alice, 1, "carol", day(4)); changes += 1                  # reassign
    w.put(alice, 1, "bob", day(8)); changes += 1                    # reassign
    assert len(w.history(alice, 1).json()) == changes
    w.status(bob, 1, "in_progress"); changes += 1
    assert len(w.history(alice, 1).json()) == changes
    # rejected attempts add nothing
    w.status(bob, 1, "in_progress")
    w.status(bob, 1, "done", note="")
    w.put(alice, 1, 99999, day(2))
    w.put(w.login("carol"), 1, "carol", day(2))
    w.status(w.login("carol"), 1, "done", note="x")
    assert len(w.history(alice, 1).json()) == changes
    w.status(bob, 1, "done", note="final"); changes += 1
    w.status(bob, 1, "done", note="again")
    w.put(alice, 1, "carol", day(2))
    assert len(w.history(alice, 1).json()) == changes
    rows = w.history(alice, 1).json()
    ids = [r["id"] for r in rows]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)
    assert [r["to_status"] for r in rows] == ["open", "open", "open", "in_progress", "done"]
    assert [r["from_status"] for r in rows] == [None, "open", "open", "open", "in_progress"]


def test_project_isolation_between_two_projects(w, alice):
    erin = w.login("erin")
    w.put(alice, 1, "bob", day(-1))
    w.put(alice, 2, "carol", day(2))
    w.put(erin, None, "dave", day(-3), pid=w.p2.id, finding=w.g[1].id)
    a_rows, b_rows = snapshot(w, alice), snapshot(w, erin, w.p2.id)
    assert {r["finding_id"] for r in a_rows} == {w.f[1].id, w.f[2].id}
    assert {r["finding_id"] for r in b_rows} == {w.g[1].id}
    sa, sb = w.summary(alice).json(), w.summary(erin, w.p2.id).json()
    assert (sa["total"], sa["overdue"]) == (2, 1)
    assert (sb["total"], sb["overdue"]) == (1, 1)
    assert [b["username"] for b in sb["by_assignee"]] == ["dave"]
    assert sorted(b["username"] for b in sa["by_assignee"]) == ["bob", "carol"]
    # carol is in both projects and sees only the requested project's data
    carol = w.login("carol")
    assert len(snapshot(w, carol)) == 2 and len(snapshot(w, carol, w.p2.id)) == 1
    # filters stay inside the project
    assert w.actions(alice, assignee_id=w.uid("dave")).json() == []
    assert w.actions(carol, w.p2.id, q="Finding").json()[0]["finding_id"] == w.g[1].id
    # status changes in one project leave the other alone
    w.status(erin, None, "done", note="done b", pid=w.p2.id, finding=w.g[1].id)
    assert w.summary(alice).json()["done"] == 0
    assert w.summary(erin, w.p2.id).json()["done"] == 1


def test_same_user_assigned_in_both_projects_is_counted_per_project(w, alice):
    erin = w.login("erin")
    w.put(alice, 1, "carol", day(-1))
    w.put(alice, 2, "carol", day(-1))
    w.put(erin, None, "carol", day(5), pid=w.p2.id, finding=w.g[1].id)
    assert w.summary(alice).json()["by_assignee"] == [
        {"assignee_id": w.uid("carol"), "username": "carol", "total": 2, "overdue": 2}]
    assert w.summary(erin, w.p2.id).json()["by_assignee"] == [
        {"assignee_id": w.uid("carol"), "username": "carol", "total": 1, "overdue": 0}]
    assert len(w.actions(alice, assignee_id=w.uid("carol")).json()) == 2


def test_assignee_in_another_project_cannot_be_assigned(w, alice):
    assert w.put(alice, 1, "erin", day(3)).status_code == 400
    assert snapshot(w, alice) == [] and w.summary(alice).json()["total"] == 0
    assert w.history(alice, 1).json() == []


def test_reassign_after_done_leaves_everything_unchanged(w, alice, bob):
    w.put(alice, 1, "bob", day(3))
    w.status(bob, 1, "done", note="finished")
    before = (snapshot(w, alice), w.history(alice, 1).json(), w.summary(alice).json())
    for who, due in (("carol", day(40)), ("bob", day(1)), ("alice", day(3))):
        assert w.put(alice, 1, who, due).status_code == 409
    assert w.status(alice, 1, "in_progress").status_code == 409
    assert (snapshot(w, alice), w.history(alice, 1).json(), w.summary(alice).json()) == before


def test_action_of_one_finding_never_leaks_into_another(w, alice, bob, carol):
    w.put(alice, 1, "bob", day(3))
    w.put(alice, 2, "carol", day(5))
    w.status(bob, 1, "done", note="only f1")
    w.put(alice, 2, "dave", day(6))
    a1, a2 = w.action_of(alice, 1), w.action_of(alice, 2)
    assert a1["id"] != a2["id"]
    assert a1["status"] == "done" and a1["completion_note"] == "only f1" and a1["assignee"]["username"] == "bob"
    assert a2["status"] == "open" and a2["completion_note"] == "" and a2["completed_at"] is None
    assert a2["assignee"]["username"] == "dave" and a2["due_date"] == day(6)
    h1, h2 = w.history(alice, 1).json(), w.history(alice, 2).json()
    assert len(h1) == 2 and len(h2) == 2
    assert not {r["id"] for r in h1} & {r["id"] for r in h2}
    assert h1[1]["note"] == "only f1"
    assert h2[1]["note"] == f"reassigned to dave due {day(6)}"
    # a finding without an action has nothing
    assert w.action_of(alice, 3) is None and w.history(alice, 3).json() == []
    assert w.status(alice, 3, "in_progress").status_code == 404


def test_many_mixed_operations_stay_consistent(w, alice, bob, carol):
    dave = w.login("dave")
    clients = {"alice": alice, "bob": bob, "carol": carol, "dave": dave}
    people = ["bob", "carol", "dave", "alice"]
    cycle = itertools.cycle(people)
    expected_hist = {}
    state = {}
    for n in range(1, 7):
        who = next(cycle)
        due = day(n - 3)
        assert w.put(alice, n, who, due).status_code == 200
        state[n] = {"who": who, "due": due, "status": "open"}
        expected_hist[n] = 1
    # reassign some, progress some, finish some, with rejected extras mixed in
    plan = [
        (1, "put", "dave", day(2)), (2, "st", "in_progress"), (3, "st", "done"), (4, "put", "carol", day(-6)),
        (5, "st", "in_progress"), (5, "put", "bob", day(4)), (6, "st", "done"), (3, "put", "bob", day(9)),
        (2, "st", "in_progress"), (6, "st", "in_progress"), (1, "st", "done"), (4, "st", "in_progress"),
    ]
    for n, kind, *rest in plan:
        s = state[n]
        if kind == "put":
            r = w.put(alice, n, rest[0], rest[1])
            if s["status"] == "done":
                assert r.status_code == 409
            else:
                assert r.status_code == 200
                s["who"], s["due"] = rest[0], rest[1]
                expected_hist[n] += 1
        else:
            target = rest[0]
            ok = {"open": ("in_progress", "done"), "in_progress": ("done",), "done": ()}[s["status"]]
            r = w.status(clients[s["who"]], n, target, note="mixed op")
            if target in ok:
                assert r.status_code == 200
                s["status"] = target
                expected_hist[n] += 1
            else:
                assert r.status_code == 409
    rows = {r["finding_id"]: r for r in snapshot(w, alice)}
    for n, s in state.items():
        a = rows[w.f[n].id]
        assert (a["assignee"]["username"], a["due_date"], a["status"]) == (s["who"], s["due"], s["status"])
        assert a["overdue"] == (s["due"] < day(0) and s["status"] != "done")
        assert (a["completed_at"] is not None) == (s["status"] == "done")
        assert (a["completion_note"] != "") == (s["status"] == "done")
        assert len(w.history(alice, n).json()) == expected_hist[n]
    s = w.summary(alice).json()
    vals = list(state.values())
    assert s["total"] == 6
    assert s["done"] == len([v for v in vals if v["status"] == "done"])
    assert s["in_progress"] == len([v for v in vals if v["status"] == "in_progress"])
    assert s["open"] == len([v for v in vals if v["status"] == "open"])
    assert s["overdue"] == len([v for v in vals if v["due"] < day(0) and v["status"] != "done"])
    due_sorted = [r["due_date"] for r in snapshot(w, alice)]
    assert due_sorted == sorted(due_sorted)
