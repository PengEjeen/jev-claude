import json

J = "application/json"
NEW = {"code": "A-050", "name": "Mobilization prep", "start_date": "2026-02-01", "end_date": "2026-02-28", "progress": 10}


def post(c, url, data):
    return c.post(url, json.dumps(data), content_type=J)


def test_list_ordered_by_code_and_create(login, pids):
    c, pid = login("bob"), pids["Apollo"]
    url = f"/api/projects/{pid}/activities"
    assert [a["code"] for a in c.get(url).json()] == ["A-100", "A-200", "A-300"]
    r = post(c, url, NEW)
    assert r.status_code == 201 and r.json()["start_date"] == "2026-02-01" and r.json()["progress"] == 10
    assert [a["code"] for a in c.get(url).json()][0] == "A-050"
    assert c.get(f"{url}/{r.json()['id']}").json()["name"] == "Mobilization prep"


def test_create_validation(login, pids):
    c, url = login("bob"), f"/api/projects/{pids['Apollo']}/activities"
    assert post(c, url, {**NEW, "code": "A-100"}).status_code == 409
    assert post(c, url, {**NEW, "end_date": "2026-01-01"}).status_code == 400
    assert post(c, url, {**NEW, "start_date": "2026-13-45"}).status_code == 400
    assert post(c, url, {**NEW, "progress": 101}).status_code == 400
    assert post(c, url, {**NEW, "name": " "}).status_code == 400


def test_patch(login, pids):
    c, url = login("bob"), f"/api/projects/{pids['Apollo']}/activities"
    a = c.get(url).json()[1]
    r = c.patch(f"{url}/{a['id']}", json.dumps({"progress": 75, "name": "Foundation works II"}), content_type=J)
    assert r.status_code == 200 and (r.json()["progress"], r.json()["name"], r.json()["code"]) == (75, "Foundation works II", "A-200")
    assert c.patch(f"{url}/{a['id']}", json.dumps({"end_date": "2000-01-01"}), content_type=J).status_code == 400
    assert c.patch(f"{url}/{a['id']}", json.dumps({"progress": -1}), content_type=J).status_code == 400


def test_project_isolation(login, pids):
    erin, alice = login("erin"), login("alice")
    apollo, borealis = pids["Apollo"], pids["Borealis"]
    assert erin.get(f"/api/projects/{apollo}/activities").status_code == 404
    assert post(erin, f"/api/projects/{apollo}/activities", NEW).status_code == 404
    a = alice.get(f"/api/projects/{apollo}/activities").json()[0]
    assert erin.get(f"/api/projects/{borealis}/activities/{a['id']}").status_code == 404
    assert erin.patch(f"/api/projects/{apollo}/activities/{a['id']}", "{}", content_type=J).status_code == 404
    assert post(erin, f"/api/projects/{borealis}/activities", {**NEW, "code": "A-100"}).status_code == 201  # codes are per project
