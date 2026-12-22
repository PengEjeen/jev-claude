"""Ticket B permissions and check order (5 points): 401, 404, 403, then 400."""
import pytest
from django.test import Client

from schedule.models import Activity

GOOD = [["N-1", "New one", "2024-03-01", "2024-03-31", "50"]]
BAD_ROW = [["N-1", "New one", "2024-03-01", "2024-03-31", "500"]]
KINDS = ["preview", "import"]


@pytest.mark.parametrize("kind", KINDS)
def test_anonymous_is_401(pid, send, make_csv, kind):
    r = send(Client(), pid["P1"], kind, make_csv(GOOD))
    assert r.status_code == 401
    assert r.json() == {"detail": r.json()["detail"]} and isinstance(r.json()["detail"], str)
    assert not Activity.objects.filter(code="N-1").exists()


@pytest.mark.parametrize("kind", KINDS)
def test_anonymous_unknown_project_is_still_401(send, make_csv, kind):
    assert send(Client(), 99999, kind, make_csv(GOOD)).status_code == 401


@pytest.mark.parametrize("kind", KINDS)
def test_non_member_is_404(login, pid, send, make_csv, kind):
    r = send(login("bout"), pid["P1"], kind, make_csv(GOOD))
    assert r.status_code == 404 and isinstance(r.json()["detail"], str)
    assert not Activity.objects.filter(code="N-1").exists()


@pytest.mark.parametrize("kind", KINDS)
def test_unknown_project_is_404(login, send, make_csv, kind):
    assert send(login("bmgr"), 99999, kind, make_csv(GOOD)).status_code == 404


@pytest.mark.parametrize("kind", KINDS)
def test_member_is_403_and_nothing_saved(login, pid, send, make_csv, snapshot, kind):
    before = snapshot()
    r = send(login("bmem"), pid["P1"], kind, make_csv(GOOD))
    assert r.status_code == 403 and isinstance(r.json()["detail"], str)
    assert snapshot() == before


@pytest.mark.parametrize("kind", KINDS)
def test_manager_of_other_project_but_member_here_is_403(login, pid, send, make_csv, kind):
    # bmgr manages P1 but is a plain member of P2
    assert send(login("bmgr"), pid["P2"], kind, make_csv(GOOD)).status_code == 403
    # bmgr2 manages P2 only, not a member of P1
    assert send(login("bmgr2"), pid["P1"], kind, make_csv(GOOD)).status_code == 404


@pytest.mark.parametrize("kind", KINDS)
def test_manager_is_allowed(login, pid, send, make_csv, kind):
    assert send(login("bmgr"), pid["P1"], kind, make_csv(GOOD)).status_code == 200
    assert send(login("bmgr2"), pid["P2"], kind, make_csv(GOOD)).status_code == 200


@pytest.mark.parametrize("kind", KINDS)
def test_order_404_before_403_before_400(login, pid, send, make_csv, kind):
    bad_header = make_csv(GOOD, header=["code", "name"])
    assert send(login("bout"), pid["P1"], kind, bad_header).status_code == 404       # outsider: 404 not 400
    assert send(login("bmem"), pid["P1"], kind, bad_header).status_code == 403       # member: 403 not 400
    assert send(login("bmem"), pid["P1"], kind, b"").status_code == 403
    assert send(login("bmem"), pid["P1"], kind, make_csv(BAD_ROW)).status_code == 403
    assert send(login("bmgr"), pid["P1"], kind, bad_header).status_code == 400       # manager: now 400
    assert send(Client(), pid["P1"], kind, bad_header).status_code == 401            # anonymous first


def test_manager_import_with_row_errors_is_400(login, pid, send, make_csv):
    assert send(login("bmgr"), pid["P1"], "import", make_csv(BAD_ROW)).status_code == 400


def test_codes_of_other_project_do_not_matter(login, pid, send, make_csv, snapshot):
    """bmgr manages P1. EX-9 exists only in P2 (and EX-1 in both): in P1 EX-9 is a new activity."""
    c = login("bmgr")
    rows = [["EX-9", "In P1 now", "2024-03-01", "2024-03-02", "1"], ["EX-1", "P1 one", "2024-03-01", "2024-03-02", "2"]]
    b = send(c, pid["P1"], "preview", make_csv(rows)).json()
    assert [x["action"] for x in b["rows"]] == ["create", "update"]
    p2_before = [t for t in snapshot() if t[1] == pid["P2"]]
    r = send(c, pid["P1"], "import", make_csv(rows))
    assert r.status_code == 200 and r.json() == {"created": 1, "updated": 1}
    assert [t for t in snapshot() if t[1] == pid["P2"]] == p2_before
    assert Activity.objects.get(project_id=pid["P1"], code="EX-9").name == "In P1 now"


def test_member_of_both_projects_scopes_by_url_project(login, pid, send, make_csv):
    """The project in the URL decides everything: bmgr is manager of P1, member of P2."""
    c = login("bmgr")
    assert send(c, pid["P1"], "import", make_csv(GOOD)).status_code == 200
    assert Activity.objects.filter(code="N-1").count() == 1
    assert Activity.objects.get(code="N-1").project_id == pid["P1"]
    assert send(c, pid["P2"], "import", make_csv(GOOD)).status_code == 403
    assert Activity.objects.filter(code="N-1").count() == 1
