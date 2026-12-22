import io

from schedule.models import Activity

HEAD = "code,name,start_date,end_date,progress\n"


def up(c, pid, text, path="import/preview"):
    f = io.BytesIO(text.encode() if isinstance(text, str) else text)
    f.name = "a.csv"
    return c.post(f"/api/projects/{pid}/activities/{path}", {"file": f})


def test_preview_and_import(login, pids):
    c, pid = login("alice"), pids["Apollo"]
    text = HEAD + "A-100,Renamed,2026-01-01,2026-01-31,50\nN-1,New,2026-02-01,2026-02-02,0\n"
    r = up(c, pid, "\ufeff" + text)
    assert r.status_code == 200 and r.json()["summary"] == {"create": 1, "update": 1, "error": 0}
    assert [x["action"] for x in r.json()["rows"]] == ["update", "create"] and r.json()["rows"][1]["line"] == 3
    assert not Activity.objects.filter(code="N-1").exists()
    assert up(c, pid, text, "import").json() == {"created": 1, "updated": 1}
    assert Activity.objects.get(project_id=pid, code="A-100").name == "Renamed"


def test_errors_roll_back(login, pids):
    c, pid = login("alice"), pids["Apollo"]
    text = HEAD + "N-1,Ok,2026-02-01,2026-02-02,1\nN-1,Dup,2026-02-01,2026-01-01,101\n"
    r = up(c, pid, text, "import")
    assert r.status_code == 400 and r.json()["detail"] == "Import has errors"
    errs = r.json()["rows"][1]["errors"]
    assert r.json()["rows"][0]["action"] == "create" and len(errs) == 3 and any("code" in e for e in errs)
    assert not Activity.objects.filter(code="N-1").exists()


def test_header_and_roles(login, pids):
    pid = pids["Apollo"]
    assert up(login("alice"), pid, "code,name\nA,B\n").status_code == 400
    assert up(login("alice"), pid, HEAD).status_code == 400
    assert up(login("bob"), pid, HEAD + "N-1,Ok,2026-02-01,2026-02-02,1\n", "import").status_code == 403
    assert up(login("erin"), pid, HEAD).status_code == 404
