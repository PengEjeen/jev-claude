"""Ticket C permissions and error order (5 points)."""
import json

from django.test import Client

from conftest import J, day


def anon_calls(w, pid, fid):
    c = Client()
    base = w.action_url(fid, pid)
    return [
        c.put(base, json.dumps({"assignee_id": w.uid("bob"), "due_date": day(3)}), content_type=J),
        c.post(base + "/status", json.dumps({"status": "in_progress", "note": ""}), content_type=J),
        c.get(base + "/history"),
        c.get(f"{w.base(pid)}/corrective-actions"),
        c.get(f"{w.base(pid)}/corrective-actions/summary"),
    ]


def test_unauthenticated_is_401_everywhere(w, alice):
    w.put(alice, 1, "bob", day(3))
    for r in anon_calls(w, w.p1.id, w.f[1].id):
        assert r.status_code == 401
        assert "detail" in r.json()
    # 401 wins over an unknown project
    for r in anon_calls(w, 99999, 99999):
        assert r.status_code == 401


def test_non_member_is_404_everywhere(w, alice):
    w.put(alice, 1, "bob", day(3))
    for name in ("frank", "erin"):  # nobody, and a manager of another project
        c = w.login(name)
        base = w.action_url(w.f[1].id)
        rs = [
            w.put(c, 1, "bob", day(5)),
            w.status(c, 1, "in_progress"),
            w.history(c, 1),
            w.actions(c),
            w.summary(c),
        ]
        assert [r.status_code for r in rs] == [404] * 5, name
        assert all("detail" in r.json() for r in rs)
    assert w.action_of(alice, 1)["due_date"] == day(3)


def test_unknown_project_is_404(w, alice):
    assert w.actions(alice, pid=99999).status_code == 404
    assert w.summary(alice, pid=99999).status_code == 404
    assert w.put(alice, 1, "bob", day(3), pid=99999).status_code == 404
    assert w.history(alice, 1, pid=99999).status_code == 404
    assert w.status(alice, 1, "in_progress", pid=99999).status_code == 404


def test_unknown_finding_is_404(w, alice, bob):
    assert w.put(alice, None, "bob", day(3), finding=99999).status_code == 404
    assert w.history(alice, None, finding=99999).status_code == 404
    assert w.status(alice, None, "in_progress", finding=99999).status_code == 404


def test_finding_of_another_project_is_404(w, alice):
    erin = w.login("erin")
    # alice (Apollo manager) addresses Borealis finding through Apollo's url
    gid = w.g[1].id
    assert w.put(alice, None, "bob", day(3), finding=gid).status_code == 404
    assert w.status(alice, None, "in_progress", finding=gid).status_code == 404
    assert w.history(alice, None, finding=gid).status_code == 404
    # carol is a member of both projects: still the wrong project url
    carol = w.login("carol")
    assert w.put(carol, None, "bob", day(3), finding=gid).status_code in (403, 404)
    assert w.status(carol, None, "in_progress", finding=gid).status_code == 404
    # and nothing was created in Borealis
    assert w.actions(erin, pid=w.p2.id).json() == []
    assert w.actions(alice).json() == []


def test_member_cannot_put(w, alice, bob):
    r = w.put(bob, 1, "bob", day(3))
    assert r.status_code == 403 and "detail" in r.json()
    assert w.actions(alice).json() == []
    w.put(alice, 1, "bob", day(3))
    r = w.put(bob, 1, "carol", day(30))
    assert r.status_code == 403
    a = w.action_of(alice, 1)
    assert a["assignee"]["username"] == "bob" and a["due_date"] == day(3)
    assert len(w.history(alice, 1).json()) == 1


def test_manager_can_put_and_assign_self(w, alice):
    assert w.put(alice, 1, "alice", day(3)).status_code == 200
    assert w.action_of(alice, 1)["assignee"]["username"] == "alice"


def test_status_assignee_other_member_and_manager(w, alice, bob, carol):
    w.put(alice, 1, "bob", day(3))
    r = w.status(carol, 1, "in_progress")
    assert r.status_code == 403 and "detail" in r.json()
    assert w.action_of(alice, 1)["status"] == "open"
    assert w.status(bob, 1, "in_progress").status_code == 200   # assignee
    assert w.status(carol, 1, "done", note="x").status_code == 403
    assert w.action_of(alice, 1)["status"] == "in_progress"
    assert w.status(alice, 1, "done", note="manager closes").status_code == 200  # manager, not assignee
    h = w.history(alice, 1).json()
    assert h[-1]["actor"]["username"] == "alice"


def test_assignee_who_is_manager_can_progress(w, alice):
    w.put(alice, 1, "alice", day(3))
    assert w.status(alice, 1, "in_progress").status_code == 200


def test_new_assignee_gains_and_old_assignee_loses_status_rights(w, alice, bob, carol):
    w.put(alice, 1, "bob", day(3))
    w.put(alice, 1, "carol", day(3))
    assert w.status(bob, 1, "in_progress").status_code == 403
    assert w.status(carol, 1, "in_progress").status_code == 200


def test_status_on_finding_without_action_is_404(w, alice, bob):
    assert w.status(alice, 1, "in_progress").status_code == 404
    assert w.status(bob, 1, "done", note="x").status_code == 404  # 404 before any role check
    assert w.history(alice, 1).status_code == 200


def test_all_members_can_read(w, alice):
    w.put(alice, 1, "bob", day(3))
    for name in ("bob", "carol", "dave", "alice"):
        c = w.login(name)
        assert w.actions(c).status_code == 200 and len(w.actions(c).json()) == 1
        assert w.summary(c).status_code == 200 and w.summary(c).json()["total"] == 1
        assert w.history(c, 1).status_code == 200 and len(w.history(c, 1).json()) == 1


def test_assignee_must_be_project_member(w, alice):
    for who in (w.uid("erin"), w.uid("frank"), 99999):  # other-project manager, no project, unknown
        r = w.put(alice, 1, who, day(3))
        assert r.status_code == 400, who
        assert "detail" in r.json()
    assert w.actions(alice).json() == []
    # erin is a member of Borealis only; carol is in both
    assert w.put(alice, 1, "carol", day(3)).status_code == 200
    erin = w.login("erin")
    assert w.put(erin, None, "alice", day(3), pid=w.p2.id, finding=w.g[1].id).status_code == 400
    assert w.put(erin, None, "dave", day(3), pid=w.p2.id, finding=w.g[1].id).status_code == 200


def test_reassign_to_non_member_is_400_and_unchanged(w, alice):
    w.put(alice, 1, "bob", day(3))
    r = w.put(alice, 1, w.uid("erin"), day(9))
    assert r.status_code == 400
    a = w.action_of(alice, 1)
    assert a["assignee"]["username"] == "bob" and a["due_date"] == day(3)
    assert len(w.history(alice, 1).json()) == 1


def test_check_order_403_before_400(w, alice, bob):
    # a member sending a well-formed but semantically invalid body (unknown assignee) gets 403, not 400
    assert bob.put(w.action_url(w.f[1].id), json.dumps({"assignee_id": 99999, "due_date": day(3)}), content_type=J).status_code == 403
    w.put(alice, 1, "bob", day(3))
    carol = w.login("carol")
    r = carol.post(w.action_url(w.f[1].id) + "/status", json.dumps({"status": "done", "note": ""}), content_type=J)
    assert r.status_code == 403


def test_check_order_404_before_403(w, alice, bob):
    # a member of Apollo on a missing finding: 404, not 403
    assert w.put(bob, None, "bob", day(3), finding=99999).status_code == 404
    # a non-member manager of another project: 404, not 403
    erin = w.login("erin")
    assert w.put(erin, 1, "bob", day(3)).status_code == 404


def test_check_order_400_before_409(w, alice, bob):
    w.put(alice, 1, "bob", day(3))
    w.status(bob, 1, "done", note="finished")
    r = w.put(alice, 1, 99999, day(5))
    assert r.status_code == 400
    r = w.status(bob, 1, "done", note="   ")
    assert r.status_code == 400
    # 403 before 409: another member repeating on a done action
    carol = w.login("carol")
    assert w.status(carol, 1, "done", note="again").status_code == 403
    assert w.status(bob, 1, "done", note="again").status_code == 409
    assert w.put(alice, 1, "carol", day(5)).status_code == 409
