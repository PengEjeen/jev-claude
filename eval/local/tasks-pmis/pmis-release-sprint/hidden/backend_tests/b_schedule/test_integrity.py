"""Ticket B data integrity (5 points): atomic import, no side effects from preview, isolation, stability, idempotency."""
from schedule.models import Activity


def row(i, **kw):
    r = {"code": f"R-{i:04d}", "name": f"Activity {i}", "start_date": "2024-01-01", "end_date": "2024-01-31", "progress": "10"}
    r.update({k: str(v) for k, v in kw.items()})
    return [r[k] for k in ("code", "name", "start_date", "end_date", "progress")]


def test_one_bad_row_among_many_saves_nothing(login, pid, send, make_csv, snapshot):
    c = login("bmgr")
    rows = [["EX-1", "Changed", "2025-01-01", "2025-01-02", "77"]] + [row(i) for i in range(30)]
    rows.insert(17, row(999, end_date="2023-12-31"))  # bad row in the middle
    rows += [row(i) for i in range(30, 50)]
    before = snapshot()
    r = send(c, pid["P1"], "import", make_csv(rows))
    assert r.status_code == 400
    b = r.json()
    assert b["detail"] == "Import has errors"
    errs = [x for x in b["rows"] if x["action"] == "error"]
    assert len(errs) == 1 and errs[0]["line"] == 19 and any("end_date" in m for m in errs[0]["errors"])
    assert len(b["rows"]) == 52
    assert snapshot() == before  # the update of EX-1 and the 50 creates were all rolled back


def test_last_row_bad_still_all_or_nothing(login, pid, send, make_csv, snapshot):
    c = login("bmgr")
    rows = [row(i) for i in range(10)] + [["EX-2", "Changed", "2025-01-01", "2025-01-02", "101"]]
    before = snapshot()
    assert send(c, pid["P1"], "import", make_csv(rows)).status_code == 400
    assert snapshot() == before


def test_duplicate_code_error_blocks_whole_import(login, pid, send, make_csv, snapshot):
    c = login("bmgr")
    rows = [row(1), row(2), row(1, name="again")]
    before = snapshot()
    r = send(c, pid["P1"], "import", make_csv(rows))
    assert r.status_code == 400
    assert [x["action"] for x in r.json()["rows"]] == ["create", "create", "error"]
    assert snapshot() == before


def test_preview_writes_nothing(login, pid, send, make_csv, snapshot):
    c = login("bmgr")
    before = snapshot()
    for rows in ([row(1), row(2)], [["EX-1", "Changed", "2025-01-01", "2025-01-02", "77"]], [row(1, progress=300)]):
        assert send(c, pid["P1"], "preview", make_csv(rows)).status_code == 200
        assert snapshot() == before
    assert Activity.objects.count() == 4


def test_isolation_same_codes_in_two_projects(login, pid, send, make_csv, snapshot):
    rows = [["EX-1", "Imported by P1", "2024-07-01", "2024-07-02", "11"], ["SHARED", "Shared P1", "2024-07-01", "2024-07-02", "12"]]
    c1 = login("bmgr")
    p2_before = [t for t in snapshot() if t[1] == pid["P2"]]
    r = send(c1, pid["P1"], "import", make_csv(rows))
    assert r.json() == {"created": 1, "updated": 1}
    assert [t for t in snapshot() if t[1] == pid["P2"]] == p2_before
    # now P2 imports the same codes: SHARED is new in P2 even though it exists in P1; EX-1 is an update there
    c2 = login("bmgr2")
    b = send(c2, pid["P2"], "preview", make_csv(rows)).json()
    assert [x["action"] for x in b["rows"]] == ["update", "create"]
    r = send(c2, pid["P2"], "import", make_csv([["EX-1", "Imported by P2", "2024-08-01", "2024-08-02", "21"], rows[1]]))
    assert r.json() == {"created": 1, "updated": 1}
    p1 = {a.code: a.name for a in Activity.objects.filter(project_id=pid["P1"])}
    p2 = {a.code: a.name for a in Activity.objects.filter(project_id=pid["P2"])}
    assert p1["EX-1"] == "Imported by P1" and p2["EX-1"] == "Imported by P2"
    assert p1["SHARED"] == "Shared P1" and p2["SHARED"] == "Shared P1"
    assert p2["EX-9"] == "Other project nine"
    assert Activity.objects.filter(project_id=pid["P3"]).count() == 0


def test_update_keeps_ids_and_untouched_rows(login, pid, send, make_csv, snapshot):
    c = login("bmgr")
    before = {t[2]: t for t in snapshot() if t[1] == pid["P1"]}
    rows = [["EX-1", "Renamed", "2024-09-01", "2024-09-30", "55"], ["NEW-1", "Brand new", "2024-09-01", "2024-09-30", "0"]]
    assert send(c, pid["P1"], "import", make_csv(rows)).json() == {"created": 1, "updated": 1}
    after = {t[2]: t for t in snapshot() if t[1] == pid["P1"]}
    assert after["EX-1"][0] == before["EX-1"][0] and after["EX-1"][1] == pid["P1"]  # same id and project
    assert after["EX-1"][3:] == ("Renamed", "2024-09-01", "2024-09-30", 55)
    assert after["EX-2"] == before["EX-2"]  # not in the file: untouched, not deleted
    assert set(after) == {"EX-1", "EX-2", "NEW-1"}
    assert after["NEW-1"][0] not in {t[0] for t in before.values()}


def test_reimport_is_idempotent(login, pid, send, make_csv, snapshot):
    c = login("bmgr")
    content = make_csv([row(i) for i in range(1, 13)] + [["EX-1", "Renamed", "2024-09-01", "2024-09-30", "55"]])
    assert send(c, pid["P1"], "import", content).json() == {"created": 12, "updated": 1}
    snap = snapshot()
    again = send(c, pid["P1"], "import", content)
    assert again.status_code == 200 and again.json() == {"created": 0, "updated": 13}
    assert snapshot() == snap  # same rows, same ids, same values
    pv = send(c, pid["P1"], "preview", content).json()
    assert pv["summary"] == {"create": 0, "update": 13, "error": 0}


def test_import_then_list_endpoint_matches(login, pid, send, make_csv):
    c = login("bmgr")
    rows = [row(i, progress=i % 101) for i in range(1, 21)]
    assert send(c, pid["P1"], "import", make_csv(rows)).json()["created"] == 20
    lst = c.get(f"/api/projects/{pid['P1']}/activities").json()
    assert len(lst) == 22
    by = {a["code"]: a for a in lst}
    for i in range(1, 21):
        a = by[f"R-{i:04d}"]
        assert (a["name"], a["start_date"], a["end_date"], a["progress"]) == (f"Activity {i}", "2024-01-01", "2024-01-31", i % 101)
    assert len(login("bmgr2").get(f"/api/projects/{pid['P2']}/activities").json()) == 2


def test_500_row_file(login, pid, send, make_csv, snapshot):
    c = login("bmgr")
    rows = [row(i, progress=i % 101) for i in range(500)]
    content = make_csv(rows)
    pv = send(c, pid["P1"], "preview", content).json()
    assert pv["summary"] == {"create": 500, "update": 0, "error": 0} and len(pv["rows"]) == 500
    assert pv["rows"][0]["line"] == 2 and pv["rows"][-1]["line"] == 501
    assert Activity.objects.filter(project_id=pid["P1"]).count() == 2
    assert send(c, pid["P1"], "import", content).json() == {"created": 500, "updated": 0}
    assert Activity.objects.filter(project_id=pid["P1"]).count() == 502
    assert send(c, pid["P1"], "import", content).json() == {"created": 0, "updated": 500}
    assert Activity.objects.filter(project_id=pid["P1"]).count() == 502


def test_500_rows_with_one_error_rolls_back(login, pid, send, make_csv, snapshot):
    c = login("bmgr")
    rows = [row(i) for i in range(500)]
    rows[499] = row(499, progress=-1)
    before = snapshot()
    r = send(c, pid["P1"], "import", make_csv(rows))
    assert r.status_code == 400 and len(r.json()["rows"]) == 500
    assert [x["action"] for x in r.json()["rows"]].count("error") == 1
    assert snapshot() == before


def test_failed_import_does_not_block_a_following_good_import(login, pid, send, make_csv):
    c = login("bmgr")
    assert send(c, pid["P1"], "import", make_csv([row(1), row(2, progress=500)])).status_code == 400
    assert send(c, pid["P1"], "import", make_csv([row(1), row(2)])).json() == {"created": 2, "updated": 0}
