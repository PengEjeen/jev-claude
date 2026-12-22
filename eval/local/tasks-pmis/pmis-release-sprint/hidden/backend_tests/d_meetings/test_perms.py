import pytest

from conftest import pu

WEEK = "2026-03-02"


@pytest.fixture
def one(w):
    m = w.meeting(w.P, "2026-03-03", "M")
    f = w.fu(w.P, m, "bob", "task")
    mq = w.meeting(w.Q, "2026-03-03", "MQ", author="erin")
    fq = w.fu(w.Q, mq, "carol", "qtask", who="erin")
    return {"m": m, "f": f, "mq": mq, "fq": fq}


def calls(w, one):
    """(label, method, path, body) for every ticket D endpoint of project P with valid input."""
    m, f = one["m"], one["f"]
    good = {"assignee_id": w.u["bob"].id, "description": "x", "due_date": "2026-05-01"}
    return [
        ("create", "post", pu(w, f"/meetings/{m.id}/followups"), good),
        ("list-meeting", "get", pu(w, f"/meetings/{m.id}/followups"), None),
        ("patch", "patch", pu(w, f"/followups/{f['id']}"), {"done": True}),
        ("list-project", "get", pu(w, "/followups"), None),
        ("weekly", "get", pu(w, f"/meetings/weekly?week_start={WEEK}"), None),
        ("export", "get", pu(w, f"/meetings/weekly/export?week_start={WEEK}"), None),
    ]


def do(api, method, path, body):
    return getattr(api, method)(path, body) if method in ("post", "patch") else api.get(path)


def test_unauthenticated_is_401_everywhere(w, one):
    for label, method, path, body in calls(w, one):
        r = do(w.anon, method, path, body)
        assert r.status_code == 401, label
        assert r.json() == {"detail": r.json()["detail"]}


def test_unauthenticated_beats_everything_else(w, one):
    r = w.anon.post(pu(w, "/meetings/999999/followups"), {"description": ""})
    assert r.status_code == 401
    assert w.anon.get(pu(w, "/meetings/weekly"), week_start="2026-03-03").status_code == 401


@pytest.mark.parametrize("who", ["zed", "erin"])  # no membership at all / manager of the other project only
def test_non_member_gets_404_on_every_endpoint(w, one, who):
    for label, method, path, body in calls(w, one):
        r = do(w.api(who), method, path, body)
        assert r.status_code == 404, label
        assert "detail" in r.json()


def test_non_member_gets_404_even_with_invalid_input(w, one):
    a = w.api("zed")
    m = one["m"]
    assert a.post(pu(w, f"/meetings/{m.id}/followups"), {"description": ""}).status_code == 404
    assert a.patch(pu(w, f"/followups/{one['f']['id']}"), {"description": ""}).status_code == 404
    assert a.get(pu(w, "/followups"), done="maybe").status_code == 404
    assert a.get(pu(w, "/meetings/weekly"), week_start="2026-03-03").status_code == 404
    assert a.get(pu(w, "/meetings/weekly/export"), week_start="2026-03-03").status_code == 404


def test_unknown_project_is_404(w, one):
    a = w.api("alice")
    assert a.get("/api/projects/999999/followups").status_code == 404
    assert a.get("/api/projects/999999/meetings/weekly", week_start=WEEK).status_code == 404
    assert a.get("/api/projects/999999/meetings/weekly/export", week_start=WEEK).status_code == 404
    assert a.patch(f"/api/projects/999999/followups/{one['f']['id']}", {"done": True}).status_code == 404


def test_unknown_meeting_and_followup_are_404(w, one):
    a = w.api("alice")
    good = {"assignee_id": w.u["bob"].id, "description": "x", "due_date": "2026-05-01"}
    assert a.post(pu(w, "/meetings/999999/followups"), good).status_code == 404
    assert a.get(pu(w, "/meetings/999999/followups")).status_code == 404
    assert a.patch(pu(w, "/followups/999999"), {"done": True}).status_code == 404


def test_meeting_of_another_project_is_404_even_for_member_of_both(w, one):
    good = {"assignee_id": w.u["carol"].id, "description": "x", "due_date": "2026-05-01"}
    mq = one["mq"]
    for who in ("dave", "carol"):  # members of P and Q
        a = w.api(who)
        assert a.post(pu(w, f"/meetings/{mq.id}/followups"), good).status_code == 404
        assert a.get(pu(w, f"/meetings/{mq.id}/followups")).status_code == 404
    # nothing was created in Q's meeting by the failed attempts
    assert len(w.api("erin").get(f"/api/projects/{w.Q.id}/meetings/{mq.id}/followups").json()) == 1
    # and the reverse direction
    assert w.api("dave").post(f"/api/projects/{w.Q.id}/meetings/{one['m'].id}/followups", good).status_code == 404


def test_patch_followup_of_another_project_is_404(w, one):
    fq, f = one["fq"], one["f"]
    for who in ("dave", "carol"):
        a = w.api(who)
        assert a.patch(pu(w, f"/followups/{fq['id']}"), {"done": True}).status_code == 404
        assert a.patch(f"/api/projects/{w.Q.id}/followups/{f['id']}", {"done": True}).status_code == 404
    assert w.api("erin").get(f"/api/projects/{w.Q.id}/followups").json()[0]["done"] is False
    assert w.api("alice").get(pu(w, "/followups")).json()[0]["done"] is False
    assert w.api("zed").patch(pu(w, f"/followups/{fq['id']}"), {"done": True}).status_code == 404


def test_assignee_must_be_member_of_the_project(w, one):
    m, f = one["m"], one["f"]
    a = w.api("bob")
    for uid in (w.u["zed"].id, w.u["erin"].id):
        r = a.post(pu(w, f"/meetings/{m.id}/followups"), {"assignee_id": uid, "description": "x", "due_date": "2026-05-01"})
        assert r.status_code == 400 and "detail" in r.json()
        assert a.patch(pu(w, f"/followups/{f['id']}"), {"assignee_id": uid}).status_code == 400
    # erin is a manager of Q, so she is a valid assignee there
    r = w.api("erin").post(f"/api/projects/{w.Q.id}/meetings/{one['mq'].id}/followups",
                           {"assignee_id": w.u["erin"].id, "description": "x", "due_date": "2026-05-01"})
    assert r.status_code == 201


def test_plain_member_can_create_and_edit_and_so_can_manager(w, one):
    m = one["m"]
    for who in ("bob", "carol", "dave", "alice"):
        a = w.api(who)
        r = a.post(pu(w, f"/meetings/{m.id}/followups"), {"assignee_id": w.u["carol"].id, "description": f"by {who}", "due_date": "2026-05-01"})
        assert r.status_code == 201, who
        fid = r.json()["id"]
        assert a.patch(pu(w, f"/followups/{fid}"), {"description": f"edited by {who}"}).status_code == 200
        assert a.patch(pu(w, f"/followups/{fid}"), {"done": True}).json()["done"] is True
        assert a.get(pu(w, "/followups")).status_code == 200
        assert a.get(pu(w, f"/meetings/weekly"), week_start=WEEK).status_code == 200
        assert a.get(pu(w, f"/meetings/weekly/export"), week_start=WEEK).status_code == 200


def test_member_can_edit_a_followup_assigned_to_someone_else(w, one):
    r = w.api("dave").patch(pu(w, f"/followups/{one['f']['id']}"), {"done": True})  # assigned to bob
    assert r.status_code == 200 and r.json()["done"] is True


def test_check_order_404_before_400(w, one):
    a = w.api("alice")
    bad = {"assignee_id": w.u["zed"].id, "description": "", "due_date": "2026-05-01"}
    assert a.post(pu(w, "/meetings/999999/followups"), bad).status_code == 404
    assert a.post(pu(w, f"/meetings/{one['mq'].id}/followups"), bad).status_code == 404
    assert a.patch(pu(w, "/followups/999999"), bad).status_code == 404
    assert a.post(pu(w, f"/meetings/{one['m'].id}/followups"), bad).status_code == 400
    assert a.patch(pu(w, f"/followups/{one['f']['id']}"), bad).status_code == 400


def test_check_order_404_before_400_for_malformed_fields(w, one):
    """Schema-level faults (bad date, wrong type) must not pre-empt the 404 either."""
    bad = {"assignee_id": "x", "description": "d", "due_date": "bad"}
    assert w.api("zed").post(pu(w, f"/meetings/{one['m'].id}/followups"), bad).status_code == 404
    assert w.api("zed").patch(pu(w, f"/followups/{one['f']['id']}"), bad).status_code == 404
    assert w.api("alice").post(pu(w, "/meetings/999999/followups"), bad).status_code == 404
    assert w.api("alice").patch(pu(w, "/followups/999999"), bad).status_code == 404
    assert w.api("alice").post(pu(w, f"/meetings/{one['m'].id}/followups"), bad).status_code == 400


def test_error_bodies_are_detail_objects(w, one):
    a = w.api("zed")
    for label, method, path, body in calls(w, one):
        j = do(a, method, path, body).json()
        assert isinstance(j, dict) and isinstance(j.get("detail"), str), label
    r = w.api("bob").get(pu(w, "/meetings/weekly"), week_start="2026-03-03")
    assert isinstance(r.json().get("detail"), str)
