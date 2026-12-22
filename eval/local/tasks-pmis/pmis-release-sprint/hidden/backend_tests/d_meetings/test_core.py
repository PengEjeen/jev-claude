import datetime as dt

import pytest

from conftest import ids, parse_csv, pu

HEADER = ["meeting_date", "meeting_title", "assignee", "description", "due_date", "done"]


def body(w, **kw):
    d = {"assignee_id": w.u["bob"].id, "description": "Do it", "due_date": "2026-05-01"}
    d.update(kw)
    return d


# ---------- create / list / patch ----------

def test_create_returns_201_with_full_shape(w):
    m = w.meeting(w.P, "2026-03-02")
    r = w.api("bob").post(pu(w, f"/meetings/{m.id}/followups"), body(w, assignee_id=w.u["carol"].id, description="Order steel"))
    assert r.status_code == 201
    j = r.json()
    assert {"id", "meeting_id", "assignee", "description", "due_date", "done", "done_at", "created_at", "updated_at"} <= set(j)
    assert j["meeting_id"] == m.id and j["description"] == "Order steel" and j["due_date"] == "2026-05-01"
    assert j["assignee"] == {"id": w.u["carol"].id, "username": "carol", "name": "Carol"}
    assert j["done"] is False and j["done_at"] is None
    assert isinstance(j["created_at"], str) and isinstance(j["updated_at"], str)


def test_list_for_meeting_ordered_by_id_ascending(w):
    m = w.meeting(w.P, "2026-03-02")
    assert w.api("bob").get(pu(w, f"/meetings/{m.id}/followups")).json() == []
    made = [w.fu(w.P, m, n, f"task {i}") for i, n in enumerate(["carol", "bob", "dave", "bob"])]
    r = w.api("bob").get(pu(w, f"/meetings/{m.id}/followups"))
    assert r.status_code == 200
    assert ids(r.json()) == ids(made) == sorted(ids(made))
    assert [x["description"] for x in r.json()] == ["task 0", "task 1", "task 2", "task 3"]


@pytest.mark.parametrize("desc,ok", [("x", True), ("a" * 500, True), ("a" * 501, False), ("", False), ("   ", False), ("\n\t ", False)])
def test_create_description_validation(w, desc, ok):
    m = w.meeting(w.P, "2026-03-02")
    r = w.api("alice").post(pu(w, f"/meetings/{m.id}/followups"), body(w, description=desc))
    assert r.status_code == (201 if ok else 400)
    if not ok:
        assert "detail" in r.json()
        assert w.api("alice").get(pu(w, f"/meetings/{m.id}/followups")).json() == []


@pytest.mark.parametrize("patch", [
    {"description": None}, {"due_date": None}, {"assignee_id": None},
    {"due_date": "2026-02-30"}, {"due_date": "not-a-date"}, {"due_date": "01/02/2026"},
    {"assignee_id": "abc"}, {"description": 5},
])
def test_create_rejects_bad_fields(w, patch):
    m = w.meeting(w.P, "2026-03-02")
    data = body(w)
    for k, v in patch.items():
        if v is None:
            data.pop(k)
        else:
            data[k] = v
    assert w.api("alice").post(pu(w, f"/meetings/{m.id}/followups"), data).status_code == 400


def test_create_rejects_assignee_who_is_not_a_member(w):
    m = w.meeting(w.P, "2026-03-02")
    for uid in (w.u["zed"].id, w.u["erin"].id, 999999):
        r = w.api("alice").post(pu(w, f"/meetings/{m.id}/followups"), body(w, assignee_id=uid))
        assert r.status_code == 400 and "detail" in r.json()
    assert w.api("alice").get(pu(w, f"/meetings/{m.id}/followups")).json() == []


def test_patch_each_field_and_returns_200_full_object(w):
    m = w.meeting(w.P, "2026-03-02")
    f = w.fu(w.P, m, "bob", "orig", "2026-05-01")
    url = pu(w, f"/followups/{f['id']}")
    a = w.api("carol")
    r = a.patch(url, {"description": "changed"})
    assert r.status_code == 200
    j = r.json()
    assert j["id"] == f["id"] and j["description"] == "changed" and j["due_date"] == "2026-05-01"
    assert j["assignee"]["username"] == "bob" and j["done"] is False and j["meeting_id"] == m.id
    j = a.patch(url, {"due_date": "2026-06-15"}).json()
    assert j["due_date"] == "2026-06-15" and j["description"] == "changed"
    j = a.patch(url, {"assignee_id": w.u["dave"].id}).json()
    assert j["assignee"] == {"id": w.u["dave"].id, "username": "dave", "name": "Dave"}
    j = a.patch(url, {"description": "z", "due_date": "2026-07-01", "assignee_id": w.u["carol"].id, "done": True}).json()
    assert (j["description"], j["due_date"], j["assignee"]["username"], j["done"]) == ("z", "2026-07-01", "carol", True)
    again = a.get(pu(w, f"/meetings/{m.id}/followups")).json()[0]
    assert again["description"] == "z" and again["due_date"] == "2026-07-01" and again["done"] is True


def test_patch_validation(w):
    m = w.meeting(w.P, "2026-03-02")
    f = w.fu(w.P, m, "bob", "orig", "2026-05-01")
    url = pu(w, f"/followups/{f['id']}")
    a = w.api("alice")
    for bad in [{"description": ""}, {"description": "  "}, {"description": "a" * 501}, {"due_date": "2026-13-01"},
                {"assignee_id": w.u["zed"].id}, {"assignee_id": w.u["erin"].id}, {"assignee_id": 999999}]:
        assert a.patch(url, bad).status_code == 400, bad
    assert a.patch(url, {"description": "a" * 500}).status_code == 200
    cur = a.get(pu(w, f"/meetings/{m.id}/followups")).json()[0]
    assert cur["assignee"]["username"] == "bob" and cur["due_date"] == "2026-05-01"  # failed patches changed nothing


def test_done_sets_and_clears_done_at(w):
    m = w.meeting(w.P, "2026-03-02")
    f = w.fu(w.P, m, "bob", "t")
    url = pu(w, f"/followups/{f['id']}")
    a = w.api("bob")
    j = a.patch(url, {"done": True}).json()
    assert j["done"] is True and isinstance(j["done_at"], str) and j["done_at"]
    assert a.get(pu(w, f"/meetings/{m.id}/followups")).json()[0]["done_at"] == j["done_at"]
    j = a.patch(url, {"done": False}).json()
    assert j["done"] is False and j["done_at"] is None
    assert a.get(pu(w, f"/meetings/{m.id}/followups")).json()[0]["done_at"] is None
    j = a.patch(url, {"done": True}).json()
    assert j["done"] is True and j["done_at"]


# ---------- project follow-up listing ----------

def test_project_list_shape_and_ordering(w, board):
    r = w.api("bob").get(pu(w, "/followups"))
    assert r.status_code == 200
    items = r.json()
    f = board["f"]
    assert ids(items) == [f[4]["id"], f[3]["id"], f[2]["id"], f[1]["id"], f[0]["id"]]  # held_on desc, id desc
    top = items[0]
    assert top["meeting"] == {"id": board["m"][2].id, "title": "Review", "held_on": "2026-03-16"}
    assert top["assignee"]["username"] == "bob" and top["description"] == "Update plan" and top["due_date"] == "2026-03-21"
    assert top["done"] is False and top["done_at"] is None
    done = {i["id"]: i for i in items}[f[0]["id"]]
    assert done["done"] is True and done["done_at"]


def test_project_list_ordering_uses_held_on_not_creation_order(w):
    late = w.meeting(w.P, "2026-09-01", "Late")
    early = w.meeting(w.P, "2026-01-01", "Early")
    a = w.fu(w.P, late, "bob", "a")
    b = w.fu(w.P, early, "bob", "b")  # created later, but meeting is older
    c = w.fu(w.P, late, "bob", "c")
    assert ids(w.api("bob").get(pu(w, "/followups")).json()) == [c["id"], a["id"], b["id"]]


def test_project_list_same_day_meetings_tiebreak_by_followup_id_desc(w):
    m1 = w.meeting(w.P, "2026-03-02", "one")
    m2 = w.meeting(w.P, "2026-03-02", "two")
    a = w.fu(w.P, m1, "bob", "a")
    b = w.fu(w.P, m2, "bob", "b")
    c = w.fu(w.P, m1, "bob", "c")
    assert ids(w.api("bob").get(pu(w, "/followups")).json()) == [c["id"], b["id"], a["id"]]


def test_project_list_empty(w):
    assert w.api("bob").get(pu(w, "/followups")).json() == []


@pytest.mark.parametrize("params,expect", [
    ({"from": "2026-03-09"}, [4, 3, 2]),
    ({"to": "2026-03-09"}, [2, 1, 0]),
    ({"from": "2026-03-09", "to": "2026-03-09"}, [2]),
    ({"from": "2026-03-10"}, [4, 3]),
    ({"to": "2026-03-08"}, [1, 0]),
    ({"from": "2026-03-16", "to": "2026-03-02"}, []),
    ({"assignee_id": "BOB"}, [4, 2, 0]),
    ({"done": "true"}, [3, 0]),
    ({"done": "false"}, [4, 2, 1]),
    ({"assignee_id": "BOB", "done": "false"}, [4, 2]),
    ({"assignee_id": "CAROL", "done": "true"}, [3]),
    ({"from": "2026-03-09", "assignee_id": "CAROL"}, [3]),
    ({"to": "2026-03-09", "assignee_id": "BOB", "done": "false"}, [2]),
    ({"from": "2026-03-02", "to": "2026-03-16", "assignee_id": "BOB", "done": "true"}, [0]),
    ({"assignee_id": "DAVE"}, []),
])
def test_project_list_filters(w, board, params, expect):
    params = {k: (w.u[v.lower()].id if v in ("BOB", "CAROL", "DAVE") else v) for k, v in params.items()}
    got = ids(w.api("bob").get(pu(w, "/followups"), **params).json())
    assert got == [board["f"][i]["id"] for i in expect]


@pytest.mark.parametrize("params", [
    {"from": "nope"}, {"to": "2026-13-40"}, {"from": "2026-02-30"}, {"to": "03/09/2026"},
    {"assignee_id": "abc"}, {"assignee_id": "1.5"},
    {"done": "maybe"}, {"done": "yes"}, {"done": "1"},
])
def test_project_list_invalid_filters_400(w, board, params):
    r = w.api("bob").get(pu(w, "/followups"), **params)
    assert r.status_code == 400 and "detail" in r.json()


# ---------- weekly summary ----------

def week(w, start, user="bob"):
    return w.api(user).get(pu(w, "/meetings/weekly"), week_start=start)


def test_weekly_summary_counts_and_by_assignee(w, board):
    r = week(w, "2026-03-02")
    assert r.status_code == 200
    j = r.json()
    assert j["week_start"] == "2026-03-02" and j["week_end"] == "2026-03-08"
    assert (j["meetings"], j["followups_total"], j["followups_done"], j["followups_open"]) == (1, 2, 1, 1)
    bob, carol = w.u["bob"].id, w.u["carol"].id
    assert j["by_assignee"] == [{"assignee_id": bob, "username": "bob", "total": 1, "done": 1},
                                {"assignee_id": carol, "username": "carol", "total": 1, "done": 0}]
    j = week(w, "2026-03-16").json()
    assert (j["meetings"], j["followups_total"], j["followups_done"], j["followups_open"]) == (1, 2, 1, 1)
    assert j["by_assignee"] == [{"assignee_id": bob, "username": "bob", "total": 1, "done": 0},
                                {"assignee_id": carol, "username": "carol", "total": 1, "done": 1}]


def test_weekly_counts_meetings_without_followups(w, board):
    j = week(w, "2026-03-23").json()  # only the empty meeting
    assert (j["meetings"], j["followups_total"], j["followups_done"], j["followups_open"]) == (1, 0, 0, 0)
    assert j["by_assignee"] == []


def test_weekly_empty_week(w, board):
    j = week(w, "2026-01-05").json()
    assert (j["meetings"], j["followups_total"], j["followups_done"], j["followups_open"], j["by_assignee"]) == (0, 0, 0, 0, [])
    assert j["week_end"] == "2026-01-11"


def test_weekly_by_assignee_sorted_by_username_not_id(w):
    m = w.meeting(w.P, "2026-03-03")
    for n in ["dave", "carol", "bob", "alice", "dave"]:  # carol has the lowest user id, alice sorts first
        w.fu(w.P, m, n, f"t-{n}")
    names = [x["username"] for x in week(w, "2026-03-02").json()["by_assignee"]]
    assert names == ["alice", "bob", "carol", "dave"]
    assert {x["username"]: x["total"] for x in week(w, "2026-03-02").json()["by_assignee"]}["dave"] == 2


def test_weekly_week_boundaries_monday_and_sunday_inclusive(w):
    for day in ["2026-05-31", "2026-06-01", "2026-06-07", "2026-06-08"]:  # Sun before, Mon, Sun, Mon after
        w.fu(w.P, w.meeting(w.P, day, f"at {day}"), "bob", f"fu {day}")
    j = week(w, "2026-06-01").json()
    assert j["week_end"] == "2026-06-07"
    assert (j["meetings"], j["followups_total"], j["followups_open"]) == (2, 2, 2)
    _, _, rows = parse_csv(w.api("bob").get(pu(w, "/meetings/weekly/export"), week_start="2026-06-01"))
    assert [r[0] for r in rows] == ["2026-06-01", "2026-06-07"]
    j = week(w, "2026-06-08").json()
    assert (j["meetings"], j["followups_total"]) == (1, 1)
    j = week(w, "2026-05-25").json()
    assert (j["meetings"], j["followups_total"]) == (1, 1) and j["week_end"] == "2026-05-31"


@pytest.mark.parametrize("path", ["/meetings/weekly", "/meetings/weekly/export"])
@pytest.mark.parametrize("ws", ["2026-03-03", "2026-03-08", "2026-03-01", "garbage", "2026-02-30", ""])
def test_weekly_requires_monday_week_start(w, board, path, ws):
    r = w.api("bob").get(pu(w, path), week_start=ws)
    assert r.status_code == 400 and "detail" in r.json()


@pytest.mark.parametrize("path", ["/meetings/weekly", "/meetings/weekly/export"])
def test_weekly_missing_week_start_is_400(w, board, path):
    assert w.api("bob").get(pu(w, path)).status_code == 400


# ---------- weekly CSV ----------

def export(w, start="2026-03-02", user="bob"):
    return w.api(user).get(pu(w, "/meetings/weekly/export"), week_start=start)


def test_csv_headers_filename_content_type(w, board):
    r = export(w)
    assert r.status_code == 200
    assert r["Content-Type"].replace(" ", "").lower() == "text/csv;charset=utf-8"
    assert r["Content-Disposition"].replace("  ", " ") == 'attachment; filename="weekly-report-2026-03-02.csv"'
    first = r.content.decode("utf-8-sig").splitlines()[0]
    assert first == "meeting_date,meeting_title,assignee,description,due_date,done"
    assert export(w, "2026-03-16")["Content-Disposition"].endswith('weekly-report-2026-03-16.csv"')


def test_csv_rows_order_and_yes_no(w, board):
    _, head, rows = parse_csv(export(w, "2026-03-02"))
    assert head == HEADER
    assert rows == [["2026-03-02", "Kickoff", "bob", "Order steel", "2026-03-10", "yes"],
                    ["2026-03-02", "Kickoff", "carol", "Book crane", "2026-03-11", "no"]]
    _, _, rows = parse_csv(export(w, "2026-03-16"))
    assert rows == [["2026-03-16", "Review", "carol", "Sign off", "2026-03-20", "yes"],
                    ["2026-03-16", "Review", "bob", "Update plan", "2026-03-21", "no"]]


def test_csv_ordered_by_meeting_date_asc_then_followup_id(w):
    late = w.meeting(w.P, "2026-03-06", "Late")
    early = w.meeting(w.P, "2026-03-03", "Early")
    w.fu(w.P, late, "bob", "l1")
    w.fu(w.P, early, "bob", "e1")
    w.fu(w.P, late, "bob", "l2")
    w.fu(w.P, early, "bob", "e2")
    _, _, rows = parse_csv(export(w))
    assert [r[3] for r in rows] == ["e1", "e2", "l1", "l2"]


def test_csv_meetings_without_followups_and_empty_week_have_only_header(w, board):
    text, head, rows = parse_csv(export(w, "2026-03-23"))
    assert head == HEADER and rows == []
    assert [l for l in text.splitlines() if l.strip()] == ["meeting_date,meeting_title,assignee,description,due_date,done"]
    _, _, rows = parse_csv(export(w, "2026-03-02"))
    assert all(r[1] != "Empty" for r in rows)


def test_csv_quoting_of_commas_quotes_and_newlines(w):
    m = w.meeting(w.P, "2026-03-03", 'Plan, "phase" 1')
    w.fu(w.P, m, "bob", 'He said "hi", ok')
    w.fu(w.P, m, "bob", "line1\nline2")
    w.fu(w.P, m, "bob", "plain, comma")
    w.fu(w.P, m, "bob", "한글 설명")
    r = export(w)
    text, head, rows = parse_csv(r)
    assert head == HEADER
    assert [x[1] for x in rows] == ['Plan, "phase" 1'] * 4
    assert [x[3] for x in rows] == ['He said "hi", ok', "line1\nline2", "plain, comma", "한글 설명"]
    assert all(len(x) == 6 for x in rows)
    assert '"He said ""hi"", ok"' in text
    assert '"plain, comma"' in text
    assert '"Plan, ""phase"" 1"' in text
    assert '"line1\nline2"' in text or '"line1\r\nline2"' in text


def test_csv_done_is_yes_or_no_after_toggle(w):
    m = w.meeting(w.P, "2026-03-03")
    f = w.fu(w.P, m, "bob", "t")
    assert parse_csv(export(w))[2][0][5] == "no"
    w.api("bob").patch(pu(w, f"/followups/{f['id']}"), {"done": True})
    assert parse_csv(export(w))[2][0][5] == "yes"
    w.api("bob").patch(pu(w, f"/followups/{f['id']}"), {"done": False})
    assert parse_csv(export(w))[2][0][5] == "no"


def test_unknown_week_endpoints_do_not_collide_with_meeting_detail(w, board):
    m = board["m"][0]
    assert w.api("bob").get(pu(w, f"/meetings/{m.id}")).json()["title"] == "Kickoff"
    assert week(w, "2026-03-02").status_code == 200
