import os

from conftest import assert_no_zip, unzip
from core.models import Membership, Project
from edms.models import Document


def snapshot():
    docs = list(Document.objects.order_by("id").values_list(
        "id", "project_id", "number", "title", "body", "author_id", "file", "original_name", "created_at", "updated_at"))
    return docs, Project.objects.count(), Membership.objects.count()


def media_tree(settings):
    out = {}
    for root, _, files in os.walk(settings.MEDIA_ROOT):
        for f in files:
            p = os.path.join(root, f)
            out[p] = open(p, "rb").read()
    return out


def test_nothing_changes_on_success(w, settings):
    a = w.doc(w.p1, "a.txt", b"1")
    w.doc(w.p1, "a.txt", b"2")
    before, files = snapshot(), media_tree(settings)
    unzip(w.bulk("mem", w.p1, {"all": True}))
    unzip(w.bulk("mem", w.p1, {"document_ids": [a.id]}))
    assert snapshot() == before
    assert media_tree(settings) == files


def test_nothing_changes_on_errors(w, settings):
    a = w.doc(w.p1, "a.txt", b"1")
    b = w.doc(w.p1, "b.txt", b"2")
    foreign = w.doc(w.p2, "f.txt", b"3")
    os.remove(b.file.path)
    before, files = snapshot(), media_tree(settings)
    assert w.bulk("mem", w.p1, {"document_ids": [a.id, b.id]}).status_code == 409
    assert w.bulk("mem", w.p1, {"document_ids": [a.id, foreign.id]}).status_code == 404
    assert w.bulk("mem", w.p1, {"document_ids": []}).status_code == 400
    assert w.bulk("outsider", w.p1, {"all": True}).status_code == 404
    assert w.bulk(None, w.p1, {"all": True}).status_code == 401
    assert snapshot() == before
    assert media_tree(settings) == files


def test_every_entry_equals_stored_file_bytes(w):
    blobs = {
        "empty.bin": b"",
        "binary.bin": bytes(range(256)) * 40,
        "big.dat": os.urandom(300_000),
        "crlf.txt": b"line1\r\nline2\n\x00\xff",
        "text.txt": "한글 text\n".encode(),
    }
    docs = {n: w.doc(w.p1, n, c) for n, c in blobs.items()}
    z = unzip(w.bulk("mem", w.p1, {"document_ids": [d.id for d in docs.values()]}))
    assert set(z) == set(blobs)
    for n, d in docs.items():
        with open(d.file.path, "rb") as f:
            assert z[n] == f.read() == blobs[n]


def test_duplicates_keep_their_own_bytes(w):
    ds = [w.doc(w.p1, "same.bin", os.urandom(2000)) for _ in range(5)]
    z = unzip(w.bulk("mem", w.p1, {"all": True}))
    assert sorted(z.values()) == sorted(open(d.file.path, "rb").read() for d in ds)
    assert z["same.bin"] == open(ds[0].file.path, "rb").read()
    assert z["same (5).bin"] == open(ds[4].file.path, "rb").read()


def test_project_isolation_same_file_names(w):
    a1 = w.doc(w.p1, "plan.pdf", b"ALPHA-PLAN", number="DOC-0001")
    a2 = w.doc(w.p1, "notes.txt", b"ALPHA-NOTES", number="DOC-0002")
    b1 = w.doc(w.p2, "plan.pdf", b"BETA-PLAN", number="DOC-0001")
    b2 = w.doc(w.p2, "notes.txt", b"BETA-NOTES", number="DOC-0002")
    za = unzip(w.bulk("both", w.p1, {"all": True}))
    zb = unzip(w.bulk("both", w.p2, {"all": True}))
    assert za == {"plan.pdf": b"ALPHA-PLAN", "notes.txt": b"ALPHA-NOTES"}
    assert zb == {"plan.pdf": b"BETA-PLAN", "notes.txt": b"BETA-NOTES"}
    # selecting by id in each project returns only that project's files
    assert unzip(w.bulk("both", w.p2, {"document_ids": [b1.id]})) == {"plan.pdf": b"BETA-PLAN"}
    # an id of the other project is rejected even though the same number exists here
    r = w.bulk("both", w.p2, {"document_ids": [a1.id]})
    assert r.status_code == 404
    assert_no_zip(r)
    assert a2.id != b2.id


def test_missing_file_in_one_project_isolated_from_other(w):
    a = w.doc(w.p1, "p.txt", b"A")
    b = w.doc(w.p2, "p.txt", b"B")
    os.remove(a.file.path)
    assert w.bulk("both", w.p1, {"all": True}).status_code == 409
    assert unzip(w.bulk("both", w.p2, {"all": True})) == {"p.txt": b"B"}
    assert b.id


def test_repeated_calls_are_idempotent(w):
    ds = [w.doc(w.p1, "r.txt", f"c{i}".encode()) for i in range(3)]
    body = {"document_ids": [d.id for d in ds]}
    first = unzip(w.bulk("mem", w.p1, body))
    for _ in range(3):
        r = w.bulk("mem", w.p1, body)
        assert unzip(r) == first
        assert r["Content-Disposition"] == f'attachment; filename="documents-{w.p1.id}.zip"'
    assert unzip(w.bulk("mem", w.p1, {"all": True})) == first
    # an error in between does not poison later calls
    assert w.bulk("mem", w.p1, {"document_ids": [ds[0].id, 10**7]}).status_code == 404
    assert unzip(w.bulk("mem", w.p1, body)) == first


def test_file_restored_after_409_works_again(w):
    a = w.doc(w.p1, "a.txt", b"orig")
    path = a.file.path
    os.remove(path)
    assert w.bulk("mem", w.p1, {"document_ids": [a.id]}).status_code == 409
    with open(path, "wb") as f:
        f.write(b"back")
    assert unzip(w.bulk("mem", w.p1, {"document_ids": [a.id]})) == {"a.txt": b"back"}


def test_fifty_documents_selected(w):
    ds = [w.doc(w.p1, f"file{i:02d}.txt", f"body{i}".encode() * 50) for i in range(50)]
    z = unzip(w.bulk("mem", w.p1, {"document_ids": [d.id for d in ds]}))
    assert z == {f"file{i:02d}.txt": f"body{i}".encode() * 50 for i in range(50)}


def test_fifty_documents_same_name_all_true(w):
    ds = [w.doc(w.p1, "same.txt", f"v{i}".encode()) for i in range(50)]
    z = unzip(w.bulk("mem", w.p1, {"all": True}))
    assert len(z) == 50
    assert z["same.txt"] == b"v0" and z["same (2).txt"] == b"v1" and z["same (50).txt"] == b"v49"
    assert len(ds) == 50


def test_max_200_selection(w):
    ds = [w.doc(w.p1, f"d{i}.txt", f"{i}".encode()) for i in range(200)]
    z = unzip(w.bulk("mem", w.p1, {"document_ids": [d.id for d in ds]}))
    assert len(z) == 200 and z["d199.txt"] == b"199"
