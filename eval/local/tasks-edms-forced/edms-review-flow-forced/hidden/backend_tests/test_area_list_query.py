"""Area 3: search, filters, pagination, ordering of the document list (15 pts)."""
import pytest

B = "/api/projects"


@pytest.fixture
def docs(world):
    """12 documents in P1, deterministic titles; statuses driven through the public endpoints.
    d[i] has number DOC-00ii (i=1..12)."""
    w = world
    titles = ["Budget Plan", "Safety manual", "BUDGET review", "Network design", "Risk register", "Plan B",
              "Invoice rules", "Onboarding", "Test report", "Release notes", "Alpha_100%", "Zeta"]
    d = {}
    for i, t in enumerate(titles, 1):
        d[i] = w.mkdoc(w.p1, w.author if i % 2 else w.member, t)
    w.in_review(d[1], reviewer=w.rev1)
    w.in_review(d[2], reviewer=w.rev1)
    w.in_review(d[3], reviewer=w.rev2)
    w.approved(d[4], reviewer=w.rev1)
    w.rejected(d[5], reviewer=w.rev2)
    w.rejected(d[6], reviewer=w.rev1)
    w.approved(d[7], reviewer=w.rev2)
    # forced, distinct updated_at: higher index = newer
    for i, doc in d.items():
        w.set_updated(doc, w.now - w.delta(hours=100 - i))
    w.d = d
    return w


def ids(resp):
    assert resp.status_code == 200, resp.content
    return [x["id"] for x in resp.json()]


def D(w, *idx):
    return [w.d[i].id for i in idx]


def test_list_is_array_with_total_header_and_new_keys(docs):
    w = docs
    r = w.login(w.author).listing(w.p1)
    assert r.status_code == 200 and isinstance(r.json(), list) and len(r.json()) == 12
    assert r["X-Total-Count"] == "12"
    row = r.json()[0]
    for k in ("id", "number", "title", "author", "created_at", "updated_at", "status", "reviewer"):
        assert k in row


def test_default_order_is_updated_at_desc(docs):
    w = docs
    assert ids(w.login(w.author).listing(w.p1)) == D(w, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1)


def test_equal_updated_at_ties_break_by_id_desc(docs):
    w = docs
    for doc in w.d.values():
        w.set_updated(doc, w.now)
    assert ids(w.login(w.author).listing(w.p1)) == D(w, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1)
    # a mix: three docs share an older timestamp
    for i in (3, 5, 9):
        w.set_updated(w.d[i], w.now - w.delta(days=1))
    got = ids(w.login(w.author).listing(w.p1))
    assert got[-3:] == D(w, 9, 5, 3) and got[:9] == D(w, 12, 11, 10, 8, 7, 6, 4, 2, 1)


def test_status_change_moves_document_to_the_top(docs):
    w = docs
    assert w.login(w.rev1).approve(w.p1, w.d[1]).status_code == 200
    assert ids(w.login(w.author).listing(w.p1))[0] == w.d[1].id


def test_search_title_is_case_insensitive(docs):
    w = docs
    a = w.login(w.author)
    assert ids(a.listing(w.p1, q="budget")) == D(w, 3, 1)
    assert ids(a.listing(w.p1, q="BUDGET")) == D(w, 3, 1)
    assert ids(a.listing(w.p1, q="BuDgEt Pl")) == D(w, 1)


def test_search_matches_number_case_insensitively(docs):
    w = docs
    a = w.login(w.author)
    assert ids(a.listing(w.p1, q="DOC-0007")) == D(w, 7)
    assert ids(a.listing(w.p1, q="doc-0007")) == D(w, 7)
    assert ids(a.listing(w.p1, q="0012")) == D(w, 12)


def test_search_is_substring_not_prefix(docs):
    w = docs
    assert ids(w.login(w.author).listing(w.p1, q="plan")) == D(w, 6, 1)  # Plan B, Budget Plan


def test_search_ignores_surrounding_whitespace(docs):
    w = docs
    a = w.login(w.author)
    assert ids(a.listing(w.p1, q="  budget  ")) == D(w, 3, 1)
    assert ids(a.listing(w.p1, q=" DOC-0007 ")) == D(w, 7)


def test_empty_q_means_not_given(docs):
    w = docs
    r = w.login(w.author).listing(w.p1, q="")
    assert r.status_code == 200 and len(r.json()) == 12 and r["X-Total-Count"] == "12"


def test_search_without_match_is_empty_with_zero_total(docs):
    w = docs
    r = w.login(w.author).listing(w.p1, q="no-such-thing")
    assert r.status_code == 200 and r.json() == [] and r["X-Total-Count"] == "0"


def test_search_percent_and_underscore_are_literal(docs):
    w = docs
    a = w.login(w.author)
    assert ids(a.listing(w.p1, q="100%")) == D(w, 11)
    assert ids(a.listing(w.p1, q="a_1")) == D(w, 11)
    assert ids(a.listing(w.p1, q="%")) == D(w, 11)


@pytest.mark.parametrize("status,expected", [("draft", (12, 11, 10, 9, 8)), ("in_review", (3, 2, 1)),
                                             ("approved", (7, 4)), ("rejected", (6, 5))])
def test_status_filter(docs, status, expected):
    w = docs
    r = w.login(w.author).listing(w.p1, status=status)
    assert ids(r) == D(w, *expected) and r["X-Total-Count"] == str(len(expected))


@pytest.mark.parametrize("bad", ["done", "DRAFT", "in review", "approved,rejected"])
def test_invalid_status_is_400(docs, bad):
    w = docs
    r = w.login(w.author).listing(w.p1, status=bad)
    assert r.status_code == 400 and "detail" in r.json()


def test_reviewer_filter(docs):
    w = docs
    a = w.login(w.author)
    assert ids(a.listing(w.p1, reviewer_id=w.rev1.id)) == D(w, 6, 4, 2, 1)
    assert ids(a.listing(w.p1, reviewer_id=w.rev2.id)) == D(w, 7, 5, 3)
    r = a.listing(w.p1, reviewer_id=w.author_rev.id)
    assert r.status_code == 200 and r.json() == [] and r["X-Total-Count"] == "0"


@pytest.mark.parametrize("bad", ["abc", "1.5", "1,2"])
def test_reviewer_id_not_integer_is_400(docs, bad):
    w = docs
    assert w.login(w.author).listing(w.p1, reviewer_id=bad).status_code == 400


def test_awaiting_my_review(docs):
    w = docs
    assert ids(w.login(w.rev1).listing(w.p1, awaiting_my_review="true")) == D(w, 2, 1)
    assert ids(w.login(w.rev2).listing(w.p1, awaiting_my_review="true")) == D(w, 3)
    assert ids(w.login(w.author).listing(w.p1, awaiting_my_review="true")) == []
    assert ids(w.login(w.member).listing(w.p1, awaiting_my_review="true")) == []


def test_awaiting_my_review_excludes_decided_documents(docs):
    w = docs
    w.login(w.rev1).approve(w.p1, w.d[2])
    r = w.login(w.rev1).listing(w.p1, awaiting_my_review="true")
    assert ids(r) == D(w, 1) and r["X-Total-Count"] == "1"


def test_combined_status_and_search(docs):
    w = docs
    a = w.login(w.author)
    assert ids(a.listing(w.p1, q="budget", status="in_review")) == D(w, 3, 1)
    assert ids(a.listing(w.p1, q="budget", status="approved")) == []
    assert ids(a.listing(w.p1, q="plan", status="draft")) == []
    assert ids(a.listing(w.p1, q="plan", status="rejected")) == D(w, 6)


def test_combined_reviewer_status_search_and_paging(docs):
    w = docs
    a = w.login(w.author)
    assert ids(a.listing(w.p1, reviewer_id=w.rev1.id, status="in_review", q="doc-000")) == D(w, 2, 1)
    r = a.listing(w.p1, reviewer_id=w.rev1.id, q="doc-000", page=2, page_size=1)
    assert ids(r) == D(w, 4) and r["X-Total-Count"] == "4"
    r = w.login(w.rev1).listing(w.p1, awaiting_my_review="true", status="in_review", q="budget")
    assert ids(r) == D(w, 1)
    r = w.login(w.rev1).listing(w.p1, awaiting_my_review="true", status="approved")
    assert ids(r) == [] and r["X-Total-Count"] == "0"


def test_pagination_pages_and_total_header(docs):
    w = docs
    a = w.login(w.author)
    r1 = a.listing(w.p1, page=1, page_size=5)
    r2 = a.listing(w.p1, page=2, page_size=5)
    r3 = a.listing(w.p1, page=3, page_size=5)
    assert ids(r1) == D(w, 12, 11, 10, 9, 8)
    assert ids(r2) == D(w, 7, 6, 5, 4, 3)
    assert ids(r3) == D(w, 2, 1)
    assert r1["X-Total-Count"] == r2["X-Total-Count"] == r3["X-Total-Count"] == "12"


def test_page_past_the_end_is_empty_with_total(docs):
    w = docs
    r = w.login(w.author).listing(w.p1, page=4, page_size=5)
    assert r.status_code == 200 and r.json() == [] and r["X-Total-Count"] == "12"
    r = w.login(w.author).listing(w.p1, page=1000)
    assert r.status_code == 200 and r.json() == [] and r["X-Total-Count"] == "12"


def test_default_page_size_is_20_and_100_is_allowed(world):
    w = world
    for i in range(25):
        w.mkdoc(w.p1, w.author, "Bulk %02d" % i)
    a = w.login(w.author)
    r = a.listing(w.p1)
    assert len(r.json()) == 20 and r["X-Total-Count"] == "25"
    assert len(a.listing(w.p1, page=2).json()) == 5
    r = a.listing(w.p1, page_size=100)
    assert r.status_code == 200 and len(r.json()) == 25


@pytest.mark.parametrize("params", [{"page": 0}, {"page": -1}, {"page": "x"}, {"page_size": 0}, {"page_size": -5},
                                    {"page_size": 101}, {"page_size": "ten"}, {"page": 1.5}])
def test_invalid_paging_parameters_are_400(docs, params):
    w = docs
    r = w.login(w.author).listing(w.p1, **params)
    assert r.status_code == 400 and "detail" in r.json()


def test_total_header_present_on_every_list_response(docs):
    w = docs
    a = w.login(w.author)
    for params in ({}, {"status": "approved"}, {"q": "zzz"}, {"page": 9}, {"page_size": 3, "page": 2}):
        r = a.listing(w.p1, **params)
        assert r.status_code == 200 and r["X-Total-Count"].isdigit(), params


def test_list_only_contains_documents_of_that_project(docs):
    w = docs
    other = w.mkdoc(w.p2, w.author, "Budget in Beta")
    a = w.login(w.author)
    r = a.listing(w.p1, q="budget")
    assert other.id not in ids(r) and r["X-Total-Count"] == "2"
    r2 = a.listing(w.p2)
    assert ids(r2) == [other.id] and r2["X-Total-Count"] == "1"


def test_reviewer_filter_ignores_other_projects(docs):
    w = docs
    d2 = w.in_review(w.mkdoc(w.p2, w.author, "Beta"), reviewer=w.rev_p2, project=w.p2)
    assert d2
    assert ids(w.login(w.author).listing(w.p1, reviewer_id=w.rev_p2.id)) == []
