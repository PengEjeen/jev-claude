import json

J = "application/json"


def post(c, url, data):
    return c.post(url, json.dumps(data), content_type=J)


def test_list_create_detail(login, pids):
    c, pid = login("dave"), pids["Apollo"]
    url = f"/api/projects/{pid}/meetings"
    ms = c.get(url).json()
    assert [m["held_on"] for m in ms] == ["2026-03-16", "2026-03-09", "2026-03-02"]  # newest first
    r = post(c, url, {"title": "Ad hoc", "held_on": "2026-04-01", "body": "notes"})
    assert r.status_code == 201 and r.json()["author"]["username"] == "dave"
    assert c.get(url).json()[0]["title"] == "Ad hoc"
    assert c.get(f"{url}/{r.json()['id']}").json()["body"] == "notes"


def test_validation(login, pids):
    c, url = login("dave"), f"/api/projects/{pids['Apollo']}/meetings"
    assert post(c, url, {"title": " ", "held_on": "2026-04-01"}).status_code == 400
    assert post(c, url, {"title": "x", "held_on": "2026-02-30"}).status_code == 400
    assert post(c, url, {"title": "x"}).status_code == 400


def test_project_isolation(login, pids):
    erin, alice = login("erin"), login("alice")
    apollo, borealis = pids["Apollo"], pids["Borealis"]
    m = alice.get(f"/api/projects/{apollo}/meetings").json()[0]
    assert erin.get(f"/api/projects/{apollo}/meetings").status_code == 404
    assert post(erin, f"/api/projects/{apollo}/meetings", {"title": "x", "held_on": "2026-04-01"}).status_code == 404
    assert erin.get(f"/api/projects/{borealis}/meetings/{m['id']}").status_code == 404
