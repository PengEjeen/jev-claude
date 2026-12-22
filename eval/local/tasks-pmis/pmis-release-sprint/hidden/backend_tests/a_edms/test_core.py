import pytest

from conftest import unzip


def test_selected_documents_zip(w):
    a = w.doc(w.p1, "alpha.txt", b"AAA")
    b = w.doc(w.p1, "beta.pdf", b"BBB-bytes")
    w.doc(w.p1, "unselected.txt", b"zzz")
    r = w.bulk("mem", w.p1, {"document_ids": [a.id, b.id]})
    assert unzip(r) == {"alpha.txt": b"AAA", "beta.pdf": b"BBB-bytes"}


def test_headers(w):
    a = w.doc(w.p1, "alpha.txt")
    r = w.bulk("mgr", w.p1, {"document_ids": [a.id]})
    assert r.status_code == 200
    assert r["Content-Type"].split(";")[0].strip() == "application/zip"
    assert r["Content-Disposition"] == f'attachment; filename="documents-{w.p1.id}.zip"'
    c = w.doc(w.p2, "x.txt")
    r2 = w.bulk("both", w.p2, {"document_ids": [c.id]})
    assert r2["Content-Disposition"] == f'attachment; filename="documents-{w.p2.id}.zip"'


def test_single_id_and_entries_at_root(w):
    a = w.doc(w.p1, "only.txt", b"1")
    z = unzip(w.bulk("mem", w.p1, {"document_ids": [a.id]}))
    assert list(z) == ["only.txt"]
    assert all("/" not in n and "\\" not in n for n in z)


def test_non_ascii_name(w):
    a = w.doc(w.p1, "보고서 final.txt", "내용".encode())
    assert unzip(w.bulk("mem", w.p1, {"document_ids": [a.id]})) == {"보고서 final.txt": "내용".encode()}


def test_all_true_is_every_document_of_the_project(w):
    docs = [w.doc(w.p1, f"f{i}.txt", f"c{i}".encode()) for i in range(5)]
    w.doc(w.p2, "other.txt", b"foreign")
    z = unzip(w.bulk("mem", w.p1, {"all": True}))
    assert z == {f"f{i}.txt": f"c{i}".encode() for i in range(5)}
    assert len(z) == len(docs)


def test_all_true_in_second_project(w):
    w.doc(w.p1, "one.txt", b"1")
    w.doc(w.p2, "two.txt", b"2")
    assert unzip(w.bulk("both", w.p2, {"all": True})) == {"two.txt": b"2"}


def test_collision_renamed_in_id_order(w):
    d1 = w.doc(w.p1, "report.pdf", b"first")
    d2 = w.doc(w.p1, "report.pdf", b"second")
    # request order must not matter: ascending document id decides
    z = unzip(w.bulk("mem", w.p1, {"document_ids": [d2.id, d1.id]}))
    assert z == {"report.pdf": b"first", "report (2).pdf": b"second"}


def test_collision_three_and_four_duplicates(w):
    ds = [w.doc(w.p1, "a.txt", f"v{i}".encode()) for i in range(4)]
    z = unzip(w.bulk("mem", w.p1, {"document_ids": [d.id for d in reversed(ds)]}))
    assert z == {"a.txt": b"v0", "a (2).txt": b"v1", "a (3).txt": b"v2", "a (4).txt": b"v3"}


def test_collision_name_without_extension(w):
    ds = [w.doc(w.p1, "README", f"r{i}".encode()) for i in range(3)]
    z = unzip(w.bulk("mem", w.p1, {"document_ids": [d.id for d in ds]}))
    assert z == {"README": b"r0", "README (2)": b"r1", "README (3)": b"r2"}


def test_collision_mixed_groups_all_true(w):
    a1 = w.doc(w.p1, "x.txt", b"x1")
    b1 = w.doc(w.p1, "y.txt", b"y1")
    a2 = w.doc(w.p1, "x.txt", b"x2")
    b2 = w.doc(w.p1, "y.txt", b"y2")
    c1 = w.doc(w.p1, "z", b"z1")
    z = unzip(w.bulk("mem", w.p1, {"all": True}))
    assert z == {"x.txt": b"x1", "x (2).txt": b"x2", "y.txt": b"y1", "y (2).txt": b"y2", "z": b"z1"}


def test_unselected_same_name_does_not_force_rename(w):
    a = w.doc(w.p1, "dup.txt", b"a")
    w.doc(w.p1, "dup.txt", b"b")  # not selected
    assert unzip(w.bulk("mem", w.p1, {"document_ids": [a.id]})) == {"dup.txt": b"a"}


def test_names_stay_unique_when_renamed_name_already_exists(w):
    ds = [w.doc(w.p1, "a.txt", b"1"), w.doc(w.p1, "a (2).txt", b"2"), w.doc(w.p1, "a.txt", b"3")]
    z = unzip(w.bulk("mem", w.p1, {"document_ids": [d.id for d in ds]}))
    assert len(z) == 3 and sorted(z.values()) == [b"1", b"2", b"3"]
    assert z["a.txt"] == b"1"


def test_single_download_still_works(w):
    a = w.doc(w.p1, "single.txt", b"single-bytes")
    r = w.client("mem").get(f"/api/projects/{w.p1.id}/documents/{a.id}/download")
    assert r.status_code == 200
    assert b"".join(r.streaming_content) == b"single-bytes"
    assert "attachment" in r["Content-Disposition"] and "single.txt" in r["Content-Disposition"]


def test_list_and_detail_still_work(w):
    a = w.doc(w.p1, "single.txt", b"x")
    c = w.client("mem")
    lst = c.get(f"/api/projects/{w.p1.id}/documents").json()
    assert [d["id"] for d in lst] == [a.id]
    assert c.get(f"/api/projects/{w.p1.id}/documents/{a.id}").json()["number"] == a.number
