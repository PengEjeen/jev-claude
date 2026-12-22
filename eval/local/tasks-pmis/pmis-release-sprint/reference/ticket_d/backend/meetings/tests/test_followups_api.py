import json

J = "application/json"


def send(c, method, url, data):
    return getattr(c, method)(url, json.dumps(data), content_type=J)


def setup(login, pids):
    c, pid = login("bob"), pids["Apollo"]
    mid = c.get(f"/api/projects/{pid}/meetings").json()[-1]["id"]  # 2026-03-02
    bob = c.get("/api/auth/me").json()["id"]
    r = send(c, "post", f"/api/projects/{pid}/meetings/{mid}/followups", {"assignee_id": bob, "description": "A, \"b\"", "due_date": "2026-04-01"})
    assert r.status_code == 201
    return c, pid, mid, r.json()


def test_create_patch_and_list(login, pids):
    c, pid, mid, f = setup(login, pids)
    assert f["done"] is False and f["done_at"] is None
    r = send(c, "patch", f"/api/projects/{pid}/followups/{f['id']}", {"done": True})
    assert r.json()["done_at"]
    assert c.get(f"/api/projects/{pid}/followups", {"done": "true"}).json()[0]["meeting"]["id"] == mid
    assert c.get(f"/api/projects/{pid}/followups", {"done": "false"}).json() == []


def test_validation_and_check_order(login, pids):
    c, pid, mid, f = setup(login, pids)
    url = f"/api/projects/{pid}/meetings/{mid}/followups"
    assert send(c, "post", url, {"assignee_id": f["assignee"]["id"], "description": " ", "due_date": "2026-04-01"}).status_code == 400
    assert send(c, "post", url, {"assignee_id": "x", "description": "d", "due_date": "bad"}).status_code == 400
    assert send(c, "post", f"/api/projects/{pids['Borealis']}/meetings/{mid}/followups", {"assignee_id": "x"}).status_code == 404
    assert c.get(f"/api/projects/{pid}/meetings/weekly", {"week_start": "2026-03-03"}).status_code == 400


def test_weekly_summary_and_csv(login, pids):
    c, pid, mid, f = setup(login, pids)
    s = c.get(f"/api/projects/{pid}/meetings/weekly", {"week_start": "2026-03-02"}).json()
    assert (s["week_end"], s["followups_total"], s["followups_open"]) == ("2026-03-08", 1, 1)
    r = c.get(f"/api/projects/{pid}/meetings/weekly/export", {"week_start": "2026-03-02"})
    assert r["Content-Disposition"] == 'attachment; filename="weekly-report-2026-03-02.csv"'
    lines = r.content.decode().splitlines()
    assert lines[0] == "meeting_date,meeting_title,assignee,description,due_date,done"
    assert lines[1].endswith('bob,"A, ""b""",2026-04-01,no')
