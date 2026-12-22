import json

J = "application/json"


def call(c, method, url, data=None):
    return getattr(c, method)(url, json.dumps(data) if data is not None else None, content_type=J)


def setup(login, pids):
    pid = pids["Apollo"]
    alice, bob = login("alice"), login("bob")
    fid = alice.get(f"/api/projects/{pid}/findings").json()[0]["id"]
    uid = {m["username"]: m["id"] for m in alice.get(f"/api/projects/{pid}/members").json()}
    return pid, fid, uid, alice, bob


def test_action_lifecycle_history_and_summary(login, pids):
    pid, fid, uid, alice, bob = setup(login, pids)
    url = f"/api/projects/{pid}/findings/{fid}/action"
    assert call(bob, "put", url, {"assignee_id": uid["bob"], "due_date": "2020-01-01"}).status_code == 403
    a = call(alice, "put", url, {"assignee_id": uid["bob"], "due_date": "2020-01-01"}).json()
    assert a["status"] == "open" and a["overdue"] and a["completed_at"] is None
    assert call(alice, "put", url, {"assignee_id": 9999, "due_date": "2020-01-01"}).status_code == 400
    assert call(login("carol"), "post", url + "/status", {"status": "in_progress"}).status_code == 403
    assert call(bob, "post", url + "/status", {"status": "done", "note": " "}).status_code == 400
    assert call(bob, "post", url + "/status", {"status": "in_progress"}).status_code == 200
    assert call(bob, "post", url + "/status", {"status": "in_progress"}).status_code == 409
    assert call(bob, "post", url + "/status", {"status": "done", "note": "fixed"}).status_code == 200
    assert call(alice, "put", url, {"assignee_id": uid["bob"], "due_date": "2030-01-01"}).status_code == 409
    hist = alice.get(url + "/history").json()
    assert [(h["from_status"], h["to_status"]) for h in hist] == [(None, "open"), ("open", "in_progress"), ("in_progress", "done")]
    rows = alice.get(f"/api/projects/{pid}/corrective-actions?status=done&q=%20GUARDRAIL%20").json()
    assert len(rows) == 1 and rows[0]["completion_note"] == "fixed" and not rows[0]["overdue"] and rows[0]["finding"]["id"] == fid
    s = alice.get(f"/api/projects/{pid}/corrective-actions/summary").json()
    assert (s["total"], s["done"], s["overdue"]) == (1, 1, 0) and s["by_assignee"][0]["username"] == "bob"
    assert alice.get(f"/api/projects/{pid}/corrective-actions?status=x").status_code == 400
    assert login("erin").get(f"/api/projects/{pid}/corrective-actions").status_code == 404
