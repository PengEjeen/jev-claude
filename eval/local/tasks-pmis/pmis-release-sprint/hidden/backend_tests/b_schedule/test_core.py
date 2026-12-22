"""Ticket B core behaviour (10 points): preview rows/summary, per-column validation, duplicates, header, import result."""
import pytest

from schedule.models import Activity

OK = ["N-1", "New one", "2024-03-01", "2024-03-31", "50"]


def row_with(**kw):
    r = dict(zip(["code", "name", "start_date", "end_date", "progress"], OK))
    r.update(kw)
    return [r[k] for k in ["code", "name", "start_date", "end_date", "progress"]]


@pytest.fixture
def mgr(login):
    return login("bmgr")


@pytest.fixture
def preview_one(mgr, pid, send, make_csv):
    def _p(**kw):
        r = send(mgr, pid["P1"], "preview", make_csv([row_with(**kw)]))
        assert r.status_code == 200, r.content
        body = r.json()
        assert len(body["rows"]) == 1
        return body["rows"][0], body["summary"]
    return _p


# ---- preview shape ----

def test_preview_create_rows_and_summary(mgr, pid, send, make_csv):
    rows = [["A-1", "Alpha", "2024-03-01", "2024-03-10", "0"], ["A-2", "Beta", "2024-03-05", "2024-03-05", "100"]]
    r = send(mgr, pid["P1"], "preview", make_csv(rows))
    assert r.status_code == 200
    b = r.json()
    assert b["summary"] == {"create": 2, "update": 0, "error": 0}
    assert len(b["rows"]) == 2
    first = b["rows"][0]
    assert first == {"line": 2, "code": "A-1", "name": "Alpha", "start_date": "2024-03-01", "end_date": "2024-03-10",
                     "progress": 0, "action": "create", "errors": []}
    assert b["rows"][1]["line"] == 3 and b["rows"][1]["progress"] == 100 and b["rows"][1]["action"] == "create"


def test_preview_update_rows(mgr, pid, send, make_csv):
    rows = [["EX-1", "Renamed", "2024-04-01", "2024-04-30", "60"], ["EX-2", "Renamed two", "2024-05-01", "2024-05-02", "70"]]
    b = send(mgr, pid["P1"], "preview", make_csv(rows)).json()
    assert b["summary"] == {"create": 0, "update": 2, "error": 0}
    assert [x["action"] for x in b["rows"]] == ["update", "update"]
    assert b["rows"][0]["name"] == "Renamed" and b["rows"][0]["progress"] == 60  # shows the file's new values
    assert all(x["errors"] == [] for x in b["rows"])


def test_preview_mixed_file_lines_and_summary(mgr, pid, send, make_csv):
    rows = [
        ["EX-1", "Upd", "2024-04-01", "2024-04-30", "60"],      # line 2 update
        ["N-1", "New", "2024-04-01", "2024-04-30", "0"],        # line 3 create
        ["N-2", "Bad", "2024-04-30", "2024-04-01", "0"],        # line 4 error
        ["EX-2", "Upd2", "2024-04-01", "2024-04-30", "5"],      # line 5 update
        ["N-3", "New3", "2024-04-01", "2024-04-30", "x"],       # line 6 error
    ]
    b = send(mgr, pid["P1"], "preview", make_csv(rows)).json()
    assert b["summary"] == {"create": 1, "update": 2, "error": 2}
    assert [(x["line"], x["action"]) for x in b["rows"]] == [(2, "update"), (3, "create"), (4, "error"), (5, "update"), (6, "error")]
    assert b["rows"][2]["errors"] and any("end_date" in m for m in b["rows"][2]["errors"])
    assert b["rows"][4]["errors"] and any("progress" in m for m in b["rows"][4]["errors"])
    assert b["rows"][0]["errors"] == [] and b["rows"][1]["errors"] == []
    assert all(isinstance(m, str) for x in b["rows"] for m in x["errors"])


def test_summary_counts_match_rows(mgr, pid, send, make_csv):
    rows = [["EX-1", "u", "2024-01-01", "2024-01-02", "1"], ["Z", "", "2024-01-01", "2024-01-02", "1"], ["Y", "y", "2024-01-01", "2024-01-02", "1"]]
    b = send(mgr, pid["P1"], "preview", make_csv(rows)).json()
    for k in ("create", "update", "error"):
        assert b["summary"][k] == sum(1 for x in b["rows"] if x["action"] == k)
    assert sum(b["summary"].values()) == len(b["rows"]) == 3


# ---- per-column validation (boundaries) ----

VALID_CASES = [
    ("code", "C" * 30), ("code", "c"), ("name", "N" * 200), ("name", "n"),
    ("progress", "0"), ("progress", "100"), ("progress", "57"),
    ("start_date", "2024-02-29"),  # leap day
]


@pytest.mark.parametrize("col,val", VALID_CASES)
def test_valid_boundaries(preview_one, col, val):
    r, s = preview_one(**{col: val})
    assert r["errors"] == [] and r["action"] == "create" and s["error"] == 0


def test_same_day_dates_valid(preview_one):
    r, _ = preview_one(start_date="2024-06-10", end_date="2024-06-10")
    assert r["action"] == "create" and r["errors"] == []


INVALID_CASES = [
    ("code", "", "code"), ("code", "   ", "code"), ("code", "C" * 31, "code"),
    ("name", "", "name"), ("name", "   ", "name"), ("name", "N" * 201, "name"),
    ("start_date", "", "start_date"), ("start_date", "2024-02-30", "start_date"), ("start_date", "2023-02-29", "start_date"),
    ("start_date", "not-a-date", "start_date"), ("start_date", "2024/03/01", "start_date"), ("start_date", "01-03-2024", "start_date"),
    ("start_date", "2024-13-01", "start_date"),
    ("end_date", "", "end_date"), ("end_date", "2024-02-30", "end_date"), ("end_date", "tomorrow", "end_date"),
    ("end_date", "2024-02-29 10:00", "end_date"),
    ("end_date", "2024-02-29", "end_date"),  # before start 2024-03-01
    ("progress", "101", "progress"), ("progress", "-1", "progress"), ("progress", "abc", "progress"),
    ("progress", "", "progress"), ("progress", "5.5", "progress"), ("progress", "1000", "progress"),
]


@pytest.mark.parametrize("col,val,named", INVALID_CASES)
def test_invalid_cell_is_error_row_naming_column(preview_one, col, val, named):
    r, s = preview_one(**{col: val})
    assert r["action"] == "error"
    assert s == {"create": 0, "update": 0, "error": 1}
    assert r["errors"] and all(isinstance(m, str) and m for m in r["errors"])
    assert any(named in m for m in r["errors"]), r["errors"]


def test_end_before_start_message_names_end_date(preview_one):
    r, _ = preview_one(start_date="2024-05-10", end_date="2024-05-09")
    assert r["action"] == "error" and any("end_date" in m for m in r["errors"])


def test_each_problem_has_its_own_message(preview_one):
    r, _ = preview_one(code="", progress="500")
    assert r["action"] == "error"
    assert len(r["errors"]) == 2
    assert any("code" in m for m in r["errors"]) and any("progress" in m for m in r["errors"])


def test_three_problems_three_messages(preview_one):
    r, _ = preview_one(name="", start_date="nope", progress="-5")
    assert len(r["errors"]) == 3
    for col in ("name", "start_date", "progress"):
        assert any(col in m for m in r["errors"])


def test_existing_code_with_invalid_values_is_error_not_update(mgr, pid, send, make_csv):
    b = send(mgr, pid["P1"], "preview", make_csv([["EX-1", "x", "2024-01-01", "2024-01-02", "101"]])).json()
    assert b["rows"][0]["action"] == "error" and b["summary"] == {"create": 0, "update": 0, "error": 1}


# ---- duplicate codes ----

def test_duplicate_code_first_valid_later_errors(mgr, pid, send, make_csv):
    rows = [["D-1", "first", "2024-01-01", "2024-01-02", "1"], ["D-2", "other", "2024-01-01", "2024-01-02", "1"],
            ["D-1", "second", "2024-01-01", "2024-01-02", "2"], ["D-1", "third", "2024-01-01", "2024-01-02", "3"]]
    b = send(mgr, pid["P1"], "preview", make_csv(rows)).json()
    acts = [x["action"] for x in b["rows"]]
    assert acts == ["create", "create", "error", "error"]
    assert b["rows"][0]["errors"] == [] and b["rows"][1]["errors"] == []
    for x in b["rows"][2:]:
        assert any("code" in m for m in x["errors"])
    assert b["summary"] == {"create": 2, "update": 0, "error": 2}


def test_duplicate_of_existing_code_in_file(mgr, pid, send, make_csv):
    rows = [["EX-1", "a", "2024-01-01", "2024-01-02", "1"], ["EX-1", "b", "2024-01-01", "2024-01-02", "1"]]
    b = send(mgr, pid["P1"], "preview", make_csv(rows)).json()
    assert [x["action"] for x in b["rows"]] == ["update", "error"]
    assert any("code" in m for m in b["rows"][1]["errors"])


def test_duplicate_detected_after_trimming(mgr, pid, send, make_csv):
    rows = [["D-1", "a", "2024-01-01", "2024-01-02", "1"], ["  D-1  ", "b", "2024-01-01", "2024-01-02", "1"]]
    b = send(mgr, pid["P1"], "preview", make_csv(rows)).json()
    assert [x["action"] for x in b["rows"]] == ["create", "error"]


def test_duplicate_row_with_other_faults_lists_code_and_other_column(mgr, pid, send, make_csv):
    rows = [["D-1", "a", "2024-01-01", "2024-01-02", "1"], ["D-1", "b", "2024-01-01", "2024-01-02", "999"]]
    x = send(mgr, pid["P1"], "preview", make_csv(rows)).json()["rows"][1]
    assert x["action"] == "error"
    assert any("code" in m for m in x["errors"]) and any("progress" in m for m in x["errors"])


# ---- header matrix ----

BAD_HEADERS = {
    "missing_progress": ["code", "name", "start_date", "end_date"],
    "missing_code": ["name", "start_date", "end_date", "progress"],
    "extra_column": ["code", "name", "start_date", "end_date", "progress", "notes"],
    "renamed": ["code", "title", "start_date", "end_date", "progress"],
    "reordered": ["name", "code", "start_date", "end_date", "progress"],
    "reordered_dates": ["code", "name", "end_date", "start_date", "progress"],
    "wrong_case": ["Code", "name", "start_date", "end_date", "progress"],
    "camel": ["code", "name", "startDate", "endDate", "progress"],
    "single_col": ["code"],
}


@pytest.mark.parametrize("kind", ["preview", "import"])
@pytest.mark.parametrize("label", sorted(BAD_HEADERS))
def test_bad_header_is_400(mgr, pid, send, make_csv, kind, label):
    h = BAD_HEADERS[label]
    row = ["N-1", "x", "2024-01-01", "2024-01-02", "1"][: len(h)]
    r = send(mgr, pid["P1"], kind, make_csv([row], header=h))
    assert r.status_code == 400
    assert isinstance(r.json()["detail"], str) and r.json()["detail"]
    assert not Activity.objects.filter(code="N-1").exists()


@pytest.mark.parametrize("kind", ["preview", "import"])
def test_empty_file_is_400(mgr, pid, send, kind):
    r = send(mgr, pid["P1"], kind, b"")
    assert r.status_code == 400 and r.json()["detail"]


@pytest.mark.parametrize("kind", ["preview", "import"])
def test_header_only_is_400(mgr, pid, send, make_csv, kind):
    assert send(mgr, pid["P1"], kind, make_csv([])).status_code == 400
    assert send(mgr, pid["P1"], kind, make_csv([], trailing=False)).status_code == 400


# ---- file format tolerance ----

def test_bom_is_allowed(mgr, pid, send, make_csv):
    r = send(mgr, pid["P1"], "preview", make_csv([OK], bom=True))
    assert r.status_code == 200
    b = r.json()
    assert b["summary"] == {"create": 1, "update": 0, "error": 0} and b["rows"][0]["code"] == "N-1"


def test_bom_import_stores_clean_code(mgr, pid, send, make_csv):
    assert send(mgr, pid["P1"], "import", make_csv([OK], bom=True)).status_code == 200
    assert Activity.objects.filter(project_id=pid["P1"], code="N-1").exists()


def test_whitespace_trimmed_everywhere(mgr, pid, send, make_csv):
    rows = [["  W-1 ", "  Spaced name  ", " 2024-03-01 ", "\t2024-03-02 ", "  42 "]]
    b = send(mgr, pid["P1"], "preview", make_csv(rows)).json()
    assert b["rows"][0] == {"line": 2, "code": "W-1", "name": "Spaced name", "start_date": "2024-03-01",
                            "end_date": "2024-03-02", "progress": 42, "action": "create", "errors": []}
    assert send(mgr, pid["P1"], "import", make_csv(rows)).status_code == 200
    a = Activity.objects.get(project_id=pid["P1"], code="W-1")
    assert (a.name, str(a.start_date), str(a.end_date), a.progress) == ("Spaced name", "2024-03-01", "2024-03-02", 42)


def test_whitespace_only_row_values_are_errors(preview_one):
    r, _ = preview_one(code="   ", name="   ")
    assert r["action"] == "error"
    assert any("code" in m for m in r["errors"]) and any("name" in m for m in r["errors"])


def test_crlf_and_no_trailing_newline(mgr, pid, send, make_csv):
    rows = [["A-1", "a", "2024-03-01", "2024-03-02", "1"], ["A-2", "b", "2024-03-01", "2024-03-02", "2"]]
    for kw in ({"eol": "\r\n"}, {"trailing": False}, {"eol": "\r\n", "trailing": False}):
        b = send(mgr, pid["P1"], "preview", make_csv(rows, **kw)).json()
        assert b["summary"] == {"create": 2, "update": 0, "error": 0}, kw
        assert [x["line"] for x in b["rows"]] == [2, 3]


def test_quoted_field_with_comma_and_unicode_name(mgr, pid, send, make_csv):
    rows = [["Q-1", "Pour concrete, level 2 \"east\"", "2024-03-01", "2024-03-02", "1"], ["Q-2", "기초 공사 - 터파기", "2024-03-01", "2024-03-02", "2"]]
    assert send(mgr, pid["P1"], "import", make_csv(rows)).status_code == 200
    assert Activity.objects.get(project_id=pid["P1"], code="Q-1").name == 'Pour concrete, level 2 "east"'
    assert Activity.objects.get(project_id=pid["P1"], code="Q-2").name == "기초 공사 - 터파기"


def test_name_with_digits_and_dates_not_confused(preview_one):
    r, _ = preview_one(name="2024-99-99", code="2024-01-01")
    assert r["action"] == "create"


# ---- successful import ----

def test_import_creates_and_stores_values(mgr, pid, send, make_csv):
    rows = [["A-1", "Alpha", "2024-03-01", "2024-03-10", "0"], ["A-2", "Beta", "2024-03-05", "2024-03-06", "100"],
            ["A-3", "Gamma", "2024-12-31", "2025-01-01", "33"]]
    before = Activity.objects.filter(project_id=pid["P1"]).count()
    r = send(mgr, pid["P1"], "import", make_csv(rows))
    assert r.status_code == 200 and r.json() == {"created": 3, "updated": 0}
    assert Activity.objects.filter(project_id=pid["P1"]).count() == before + 3
    got = {a.code: (a.name, str(a.start_date), str(a.end_date), a.progress) for a in Activity.objects.filter(project_id=pid["P1"], code__startswith="A-")}
    assert got == {"A-1": ("Alpha", "2024-03-01", "2024-03-10", 0), "A-2": ("Beta", "2024-03-05", "2024-03-06", 100),
                   "A-3": ("Gamma", "2024-12-31", "2025-01-01", 33)}


def test_import_updates_existing(mgr, pid, send, make_csv):
    rows = [["EX-1", "Renamed", "2024-04-01", "2024-04-30", "60"]]
    r = send(mgr, pid["P1"], "import", make_csv(rows))
    assert r.status_code == 200 and r.json() == {"created": 0, "updated": 1}
    a = Activity.objects.get(project_id=pid["P1"], code="EX-1")
    assert (a.name, str(a.start_date), str(a.end_date), a.progress) == ("Renamed", "2024-04-01", "2024-04-30", 60)


def test_import_mixed_counts(mgr, pid, send, make_csv):
    rows = [["EX-1", "U1", "2024-04-01", "2024-04-30", "60"], ["EX-2", "U2", "2024-04-01", "2024-04-30", "61"],
            ["M-1", "C1", "2024-04-01", "2024-04-30", "1"], ["M-2", "C2", "2024-04-01", "2024-04-30", "2"], ["M-3", "C3", "2024-04-01", "2024-04-30", "3"]]
    r = send(mgr, pid["P1"], "import", make_csv(rows))
    assert r.status_code == 200 and r.json() == {"created": 3, "updated": 2}
    assert Activity.objects.filter(project_id=pid["P1"]).count() == 5


def test_import_matches_preview_prediction(mgr, pid, send, make_csv):
    rows = [["EX-1", "U1", "2024-04-01", "2024-04-30", "60"], ["M-1", "C1", "2024-04-01", "2024-04-30", "1"]]
    s = send(mgr, pid["P1"], "preview", make_csv(rows)).json()["summary"]
    r = send(mgr, pid["P1"], "import", make_csv(rows)).json()
    assert (r["created"], r["updated"]) == (s["create"], s["update"])


def test_imported_rows_visible_in_existing_list_endpoint(mgr, pid, send, make_csv):
    send(mgr, pid["P1"], "import", make_csv([["AA-0", "Listed", "2024-03-01", "2024-03-02", "9"]]))
    lst = mgr.get(f"/api/projects/{pid['P1']}/activities").json()
    row = next(a for a in lst if a["code"] == "AA-0")
    assert row["name"] == "Listed" and row["progress"] == 9 and row["start_date"] == "2024-03-01"
    assert [a["code"] for a in lst] == sorted(a["code"] for a in lst)


def test_import_400_body_shape_and_rows(mgr, pid, send, make_csv):
    rows = [["G-1", "ok", "2024-03-01", "2024-03-02", "1"], ["G-2", "bad", "2024-03-01", "2024-03-02", "200"]]
    r = send(mgr, pid["P1"], "import", make_csv(rows))
    assert r.status_code == 400
    b = r.json()
    assert b["detail"] == "Import has errors"
    assert [x["action"] for x in b["rows"]] == ["create", "error"]
    assert b["rows"] == send(mgr, pid["P1"], "preview", make_csv(rows)).json()["rows"]
