import datetime as dt

from conftest import ids, parse_csv, pu


def weekly(w, start, user="bob", pid=None):
    base = f"/api/projects/{pid or w.P.id}"
    return (w.api(user).get(f"{base}/meetings/weekly", week_start=start).json(),
            parse_csv(w.api(user).get(f"{base}/meetings/weekly/export", week_start=start))[2],
            w.api(user).get(f"{base}/followups", **{"from": start, "to": (dt.date.fromisoformat(start) + dt.timedelta(days=6)).isoformat()}).json())


def test_summary_csv_and_filtered_list_agree(w):
    days = ["2026-03-02", "2026-03-04", "2026-03-08", "2026-03-09", "2026-03-01"]
    ms = [w.meeting(w.P, d, f"M{d}") for d in days]
    w.meeting(w.P, "2026-03-05", "no followups")
    spec = [(0, "bob", True), (0, "carol", False), (1, "bob", False), (1, "dave", True), (2, "carol", True),
            (2, "bob", False), (3, "bob", False), (4, "carol", True)]
    for i, (mi, who, done) in enumerate(spec):
        w.fu(w.P, ms[mi], who, f"t{i}", done=done)
    s, rows, lst = weekly(w, "2026-03-02")
    assert s["meetings"] == 4  # 03-02, 03-04, 03-08 and the one without follow-ups
    assert s["followups_total"] == len(rows) == len(lst) == 6
    assert s["followups_done"] == sum(r[5] == "yes" for r in rows) == sum(i["done"] for i in lst) == 3
    assert s["followups_open"] == s["followups_total"] - s["followups_done"] == 3
    for e in s["by_assignee"]:
        assert e["total"] == sum(i["assignee"]["id"] == e["assignee_id"] for i in lst)
        assert e["total"] == sum(r[2] == e["username"] for r in rows)
        assert e["done"] == sum(r[2] == e["username"] and r[5] == "yes" for r in rows)
    assert sum(e["total"] for e in s["by_assignee"]) == s["followups_total"]
    assert sum(e["done"] for e in s["by_assignee"]) == s["followups_done"]
    assert sorted(r[3] for r in rows) == sorted(i["description"] for i in lst)
    # the list is newest first, the CSV oldest first
    assert [r[0] for r in rows] == sorted(r[0] for r in rows)
    assert [i["meeting"]["held_on"] for i in lst] == sorted((i["meeting"]["held_on"] for i in lst), reverse=True)


def test_patch_is_reflected_immediately_everywhere(w):
    m = w.meeting(w.P, "2026-03-03", "M")
    f1 = w.fu(w.P, m, "bob", "one")
    f2 = w.fu(w.P, m, "carol", "two")
    a = w.api("alice")
    s, rows, _ = weekly(w, "2026-03-02")
    assert (s["followups_done"], s["followups_open"]) == (0, 2)
    a.patch(pu(w, f"/followups/{f1['id']}"), {"done": True})
    s, rows, lst = weekly(w, "2026-03-02")
    assert (s["followups_done"], s["followups_open"]) == (1, 1)
    assert [r[5] for r in rows] == ["yes", "no"]
    a.patch(pu(w, f"/followups/{f1['id']}"), {"done": False})
    assert weekly(w, "2026-03-02")[0]["followups_done"] == 0
    a.patch(pu(w, f"/followups/{f2['id']}"), {"assignee_id": w.u["dave"].id, "description": "two!", "due_date": "2026-12-24", "done": True})
    s, rows, lst = weekly(w, "2026-03-02")
    assert {e["username"]: (e["total"], e["done"]) for e in s["by_assignee"]} == {"bob": (1, 0), "dave": (1, 1)}
    assert rows[1] == ["2026-03-03", "M", "dave", "two!", "2026-12-24", "yes"]
    assert [i for i in lst if i["id"] == f2["id"]][0]["assignee"]["username"] == "dave"
    # filters see the change too
    assert ids(w.api("bob").get(pu(w, "/followups"), done="true", assignee_id=w.u["dave"].id).json()) == [f2["id"]]
    assert w.api("bob").get(pu(w, "/followups"), assignee_id=w.u["carol"].id).json() == []


def test_new_followup_shows_up_in_summary_immediately(w):
    m = w.meeting(w.P, "2026-03-03", "M")
    assert weekly(w, "2026-03-02")[0]["followups_total"] == 0
    for n in range(1, 4):
        w.fu(w.P, m, "bob", f"n{n}")
        assert weekly(w, "2026-03-02")[0]["followups_total"] == n


def test_project_isolation_between_two_projects(w):
    mp = w.meeting(w.P, "2026-03-03", "PM")
    mq = w.meeting(w.Q, "2026-03-03", "QM", author="erin")
    fp = [w.fu(w.P, mp, "bob", "p1"), w.fu(w.P, mp, "carol", "p2", done=True)]
    fq = [w.fu(w.Q, mq, "carol", "q1", who="erin"), w.fu(w.Q, mq, "dave", "q2", who="erin"), w.fu(w.Q, mq, "dave", "q3", who="erin", done=True)]
    sp, rp, lp = weekly(w, "2026-03-02", "alice", w.P.id)
    sq, rq, lq = weekly(w, "2026-03-02", "erin", w.Q.id)
    assert (sp["meetings"], sp["followups_total"], sp["followups_done"]) == (1, 2, 1)
    assert (sq["meetings"], sq["followups_total"], sq["followups_done"]) == (1, 3, 1)
    assert ids(lp) == sorted(ids(fp), reverse=True) and ids(lq) == sorted(ids(fq), reverse=True)
    assert [r[3] for r in rp] == ["p1", "p2"] and [r[3] for r in rq] == ["q1", "q2", "q3"]
    assert {e["username"] for e in sp["by_assignee"]} == {"bob", "carol"}
    assert {e["username"] for e in sq["by_assignee"]} == {"carol", "dave"}
    # carol belongs to both projects and still sees only the project she asks for
    assert ids(w.api("carol").get(pu(w, "/followups")).json()) == ids(lp)
    assert ids(w.api("carol").get(f"/api/projects/{w.Q.id}/followups").json()) == ids(lq)
    # editing in one project leaves the other untouched
    w.api("alice").patch(pu(w, f"/followups/{fp[0]['id']}"), {"done": True})
    assert weekly(w, "2026-03-02", "erin", w.Q.id)[0]["followups_done"] == 1


def test_assignee_reassign_keeps_ids_stable(w, board):
    a = w.api("alice")
    m = board["m"][0]
    before = a.get(pu(w, f"/meetings/{m.id}/followups")).json()
    target = before[0]
    j = a.patch(pu(w, f"/followups/{target['id']}"), {"assignee_id": w.u["dave"].id}).json()
    assert j["id"] == target["id"] and j["meeting_id"] == m.id and j["created_at"] == target["created_at"]
    after = a.get(pu(w, f"/meetings/{m.id}/followups")).json()
    assert ids(after) == ids(before)
    assert after[0]["assignee"]["username"] == "dave" and after[1] == before[1]
    assert len(a.get(pu(w, "/followups")).json()) == 5
    assert ids(a.get(pu(w, "/followups"), assignee_id=w.u["dave"].id).json()) == [target["id"]]
    # reassigning back and forth keeps everything stable
    for who in ("carol", "bob", "carol"):
        a.patch(pu(w, f"/followups/{target['id']}"), {"assignee_id": w.u[who].id})
    assert ids(a.get(pu(w, f"/meetings/{m.id}/followups")).json()) == ids(before)
    assert len(a.get(pu(w, "/followups")).json()) == 5


def test_followups_never_appear_under_another_meeting(w, board):
    a = w.api("bob")
    owner = {}
    for mt, fs in zip(board["m"], [[0, 1], [2], [3, 4], []]):
        for i in fs:
            owner[board["f"][i]["id"]] = mt.id
    for mt in board["m"]:
        got = a.get(pu(w, f"/meetings/{mt.id}/followups")).json()
        assert all(owner[g["id"]] == mt.id and g["meeting_id"] == mt.id for g in got)
        assert len(got) == sum(1 for v in owner.values() if v == mt.id)
    # editing one follow-up never moves it
    fid = board["f"][2]["id"]
    w.api("alice").patch(pu(w, f"/followups/{fid}"), {"description": "moved?", "done": True})
    assert [g["id"] for g in a.get(pu(w, f"/meetings/{board['m'][1].id}/followups")).json()] == [fid]
    assert fid not in ids(a.get(pu(w, f"/meetings/{board['m'][0].id}/followups")).json())
    # a follow-up created on one meeting only shows under it
    new = w.fu(w.P, board["m"][3], "bob", "late one")
    assert ids(a.get(pu(w, f"/meetings/{board['m'][3].id}/followups")).json()) == [new["id"]]
    assert new["id"] not in ids(a.get(pu(w, f"/meetings/{board['m'][2].id}/followups")).json())


def test_many_followups(w):
    m1 = w.meeting(w.P, "2026-03-03", "big")
    m2 = w.meeting(w.P, "2026-03-05", "other")
    made1 = [w.fu(w.P, m1, ["bob", "carol", "dave"][i % 3], f"a{i:03d}", done=(i % 4 == 0)) for i in range(60)]
    made2 = [w.fu(w.P, m2, ["bob", "alice"][i % 2], f"b{i:03d}") for i in range(40)]
    a = w.api("bob")
    got1 = a.get(pu(w, f"/meetings/{m1.id}/followups")).json()
    assert ids(got1) == ids(made1) and len(got1) == 60
    assert len(a.get(pu(w, f"/meetings/{m2.id}/followups")).json()) == 40
    lst = a.get(pu(w, "/followups")).json()
    assert len(lst) == 100 and ids(lst[:40]) == sorted(ids(made2), reverse=True) and ids(lst[40:]) == sorted(ids(made1), reverse=True)
    s, rows, _ = weekly(w, "2026-03-02")
    assert s["meetings"] == 2 and s["followups_total"] == 100 and s["followups_done"] == 15 and s["followups_open"] == 85
    assert len(rows) == 100
    assert [r[3] for r in rows] == [f"a{i:03d}" for i in range(60)] + [f"b{i:03d}" for i in range(40)]
    by = {e["username"]: (e["total"], e["done"]) for e in s["by_assignee"]}
    assert by == {"alice": (20, 0), "bob": (20 + 20, 5 + 0), "carol": (20, 5), "dave": (20, 5)}
    assert [e["username"] for e in s["by_assignee"]] == sorted(by)
