import os

import pytest

from conftest import assert_no_zip, detail, unzip


def test_unauthenticated_is_401(w):
    a = w.doc(w.p1, "a.txt")
    r = w.bulk(None, w.p1, {"document_ids": [a.id]})
    assert r.status_code == 401
    assert_no_zip(r)
    assert w.bulk(None, w.p1, {"all": True}).status_code == 401


def test_401_wins_over_404_and_400(w):
    assert w.bulk(None, 99999, {"document_ids": [1]}).status_code == 401
    assert w.bulk(None, w.p1, {"nonsense": 1}).status_code == 401


def test_non_member_is_404(w):
    a = w.doc(w.p1, "a.txt")
    for body in ({"document_ids": [a.id]}, {"all": True}):
        r = w.bulk("outsider", w.p1, body)
        assert r.status_code == 404
        assert_no_zip(r)
        detail(r)
    # member of Beta only is an outsider for Alpha
    c = w.client("outsider")
    assert w.bulk(c, w.p1, {"all": True}).status_code == 404


def test_unknown_project_is_404(w):
    assert w.bulk("mem", 987654, {"all": True}).status_code == 404


def test_member_and_manager_both_allowed(w):
    a = w.doc(w.p1, "a.txt", b"1")
    assert unzip(w.bulk("mem", w.p1, {"document_ids": [a.id]})) == {"a.txt": b"1"}
    assert unzip(w.bulk("mgr", w.p1, {"document_ids": [a.id]})) == {"a.txt": b"1"}


def test_unknown_id_is_404_and_nothing_returned(w):
    a = w.doc(w.p1, "a.txt")
    r = w.bulk("mem", w.p1, {"document_ids": [a.id, a.id + 100000]})
    assert r.status_code == 404
    assert_no_zip(r)
    detail(r)


def test_foreign_project_id_is_404_and_nothing_returned(w):
    a = w.doc(w.p1, "a.txt")
    foreign = w.doc(w.p2, "secret.txt", b"secret")
    r = w.bulk("both", w.p1, {"document_ids": [a.id, foreign.id]})  # user belongs to both projects
    assert r.status_code == 404
    assert_no_zip(r)
    assert b"secret" not in r.content


def test_only_foreign_id_is_404(w):
    foreign = w.doc(w.p2, "secret.txt")
    assert w.bulk("mem", w.p1, {"document_ids": [foreign.id]}).status_code == 404


def test_missing_file_is_409_naming_the_document(w):
    a = w.doc(w.p1, "a.txt", b"1")
    b = w.doc(w.p1, "b.txt", b"2")
    c = w.doc(w.p1, "c.txt", b"3")
    os.remove(b.file.path)
    r = w.bulk("mem", w.p1, {"document_ids": [a.id, b.id, c.id]})
    assert r.status_code == 409
    assert b.number in detail(r)
    assert_no_zip(r)


def test_missing_file_with_all_true_is_409(w):
    a = w.doc(w.p1, "a.txt", b"1")
    b = w.doc(w.p1, "b.txt", b"2")
    os.remove(a.file.path)
    r = w.bulk("mgr", w.p1, {"all": True})
    assert r.status_code == 409
    assert a.number in detail(r)
    assert_no_zip(r)


def test_other_project_missing_file_does_not_affect_this_project(w):
    a = w.doc(w.p1, "a.txt", b"1")
    other = w.doc(w.p2, "o.txt", b"2")
    os.remove(other.file.path)
    assert unzip(w.bulk("mem", w.p1, {"all": True})) == {"a.txt": b"1"}


INVALID = [
    ("both keys", {"document_ids": [1], "all": True}),
    ("empty object", {}),
    ("empty list", {"document_ids": []}),
    ("duplicates", {"document_ids": [1, 2, 1]}),
    ("more than 200", {"document_ids": list(range(1, 202))}),
    ("string element", {"document_ids": ["abc"]}),
    ("float element", {"document_ids": [1.5]}),
    ("null element", {"document_ids": [None]}),
    ("list of lists", {"document_ids": [[1]]}),
    ("ids not a list", {"document_ids": 5}),
    ("ids null", {"document_ids": None}),
    ("all false alone", {"all": False}),
    ("all string", {"all": "yes"}),
    ("unrelated key", {"ids": [1]}),
    ("top-level list", [1, 2]),
]


@pytest.mark.parametrize("name,body", INVALID, ids=[n for n, _ in INVALID])
def test_invalid_body_is_400(w, name, body):
    w.doc(w.p1, "a.txt")
    r = w.bulk("mem", w.p1, body)
    assert r.status_code == 400, name
    assert_no_zip(r)
    detail(r)


def test_400_for_not_json_and_empty_body(w):
    w.doc(w.p1, "a.txt")
    assert w.bulk("mem", w.p1, None, raw="not json{").status_code == 400
    assert w.bulk("mem", w.p1, None, raw="").status_code == 400


def test_exactly_200_ids_pass_validation(w):
    r = w.bulk("mem", w.p1, {"document_ids": list(range(500000, 500200))})
    assert r.status_code == 404  # valid shape, ids unknown


def test_order_404_before_400(w):
    r = w.bulk("outsider", w.p1, {"document_ids": []})
    assert r.status_code == 404
    assert w.bulk("outsider", w.p1, {}).status_code == 404


def test_order_400_before_404(w):
    foreign = w.doc(w.p2, "x.txt")
    r = w.bulk("mem", w.p1, {"document_ids": [foreign.id, foreign.id]})
    assert r.status_code == 400


def test_order_400_before_409(w):
    a = w.doc(w.p1, "a.txt")
    os.remove(a.file.path)
    assert w.bulk("mem", w.p1, {"document_ids": [a.id, a.id]}).status_code == 400
    assert w.bulk("mem", w.p1, {"document_ids": [a.id], "all": True}).status_code == 400


def test_order_404_before_409(w):
    a = w.doc(w.p1, "a.txt")
    foreign = w.doc(w.p2, "x.txt")
    os.remove(a.file.path)
    r = w.bulk("mem", w.p1, {"document_ids": [a.id, foreign.id]})
    assert r.status_code == 404
