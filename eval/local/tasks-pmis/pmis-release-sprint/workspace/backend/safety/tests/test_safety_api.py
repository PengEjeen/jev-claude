import json

J = "application/json"


def post(c, url, data):
    return c.post(url, json.dumps(data), content_type=J)


def test_inspections_list_create_detail(login, pids):
    c, pid = login("carol"), pids["Apollo"]
    url = f"/api/projects/{pid}/inspections"
    assert len(c.get(url).json()) == 2
    r = post(c, url, {"title": "Night walk", "inspected_on": "2026-03-20"})
    assert r.status_code == 201 and r.json()["inspector"]["username"] == "carol"
    assert c.get(f"{url}/{r.json()['id']}").json()["title"] == "Night walk"
    assert post(c, url, {"title": " ", "inspected_on": "2026-03-20"}).status_code == 400
    assert post(c, url, {"title": "x", "inspected_on": "nope"}).status_code == 400


def test_findings_list_filter_create(login, pids):
    c, pid = login("bob"), pids["Apollo"]
    ins = c.get(f"/api/projects/{pid}/inspections").json()
    assert len(c.get(f"/api/projects/{pid}/findings").json()) == 3
    first = [i for i in ins if i["title"] == "Site walk"][0]
    assert len(c.get(f"/api/projects/{pid}/findings?inspection_id={first['id']}").json()) == 2
    r = post(c, f"/api/projects/{pid}/findings", {"inspection_id": first["id"], "description": "Exposed rebar", "severity": "high"})
    assert r.status_code == 201 and r.json()["number"] == "FND-0004" and r.json()["severity"] == "high"
    assert c.get(f"/api/projects/{pid}/findings/{r.json()['id']}").json()["description"] == "Exposed rebar"
    bad = {"inspection_id": first["id"], "description": "x"}
    assert post(c, f"/api/projects/{pid}/findings", {**bad, "severity": "extreme"}).status_code == 400
    assert post(c, f"/api/projects/{pid}/findings", {**bad, "inspection_id": 9999}).status_code == 400


def test_project_isolation(login, pids):
    erin, alice = login("erin"), login("alice")
    apollo, borealis = pids["Apollo"], pids["Borealis"]
    ins = alice.get(f"/api/projects/{apollo}/inspections").json()[0]
    assert erin.get(f"/api/projects/{apollo}/inspections").status_code == 404
    assert erin.get(f"/api/projects/{apollo}/findings").status_code == 404
    assert erin.get(f"/api/projects/{borealis}/inspections/{ins['id']}").status_code == 404
    # an inspection of another project cannot receive findings
    r = post(erin, f"/api/projects/{borealis}/findings", {"inspection_id": ins["id"], "description": "x"})
    assert r.status_code == 400
    f = alice.get(f"/api/projects/{apollo}/findings").json()[0]
    assert erin.get(f"/api/projects/{borealis}/findings/{f['id']}").status_code == 404
