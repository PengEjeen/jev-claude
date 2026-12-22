from typing import List, Optional

from django.contrib.auth import authenticate, login, logout
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from ninja import NinjaAPI, Schema
from ninja.errors import AuthenticationError, HttpError, ValidationError
from pydantic import Field

from .models import Document, Membership, Project, ReviewEvent


class SessionAuth:
    def __call__(self, request):
        return request.user if request.user.is_authenticated else None


api = NinjaAPI(auth=SessionAuth(), docs_url=None)


@api.exception_handler(ValidationError)
def on_validation(request, exc):
    return api.create_response(request, {"detail": "Invalid request"}, status=400)


@api.exception_handler(HttpError)
def on_http_error(request, exc):
    return api.create_response(request, {"detail": str(exc)}, status=exc.status_code)


@api.exception_handler(AuthenticationError)
def on_auth(request, exc):
    return api.create_response(request, {"detail": "Not authenticated"}, status=401)


class UserOut(Schema):
    id: int
    username: str
    name: str


def user_out(u):
    return {"id": u.id, "username": u.username, "name": u.first_name}


class LoginIn(Schema):
    username: str
    password: str


class DocumentIn(Schema):
    title: str = Field(min_length=1, max_length=200)
    body: str = ""


class ProjectOut(Schema):
    id: int
    name: str
    role: str


class MemberOut(Schema):
    id: int
    username: str
    name: str
    role: str


class DocumentOut(Schema):
    id: int
    number: str
    title: str
    author: UserOut
    status: str
    reviewer: Optional[UserOut] = None
    created_at: str
    updated_at: str


class DocumentDetailOut(DocumentOut):
    project_id: int
    body: str


STATUSES = ("draft", "in_review", "approved", "rejected")


def iso(dt):
    return dt.isoformat().replace("+00:00", "Z")


def summary(d):
    return {"id": d.id, "number": d.number, "title": d.title, "author": user_out(d.author),
            "status": d.status, "reviewer": user_out(d.reviewer) if d.reviewer else None,
            "created_at": iso(d.created_at), "updated_at": iso(d.updated_at)}


def detail(d):
    return {**summary(d), "project_id": d.project_id, "body": d.body}


def membership(request, pid):
    """The caller's membership in project pid, else 404."""
    m = Membership.objects.filter(project_id=pid, user=request.user).first()
    if m is None:
        raise HttpError(404, "Not found")
    return m


def get_document(request, pid, did):
    membership(request, pid)
    d = Document.objects.select_related("author", "reviewer").filter(project_id=pid, id=did).first()
    if d is None:
        raise HttpError(404, "Not found")
    return d


@api.post("/auth/login", auth=None, response=UserOut)
def login_view(request, data: LoginIn):
    user = authenticate(request, username=data.username, password=data.password)
    if user is None:
        raise HttpError(401, "Invalid credentials")
    login(request, user)
    return user_out(user)


@api.post("/auth/logout", auth=None, response={204: None})
def logout_view(request):
    logout(request)
    return 204, None


@api.get("/auth/me", response=UserOut)
def me(request):
    return user_out(request.user)


@api.get("/projects", response=List[ProjectOut])
def projects(request):
    ms = Membership.objects.filter(user=request.user).select_related("project").order_by("project_id")
    return [{"id": m.project_id, "name": m.project.name, "role": m.role} for m in ms]


@api.get("/projects/{pid}/members", response=List[MemberOut])
def members(request, pid: int):
    membership(request, pid)
    ms = Membership.objects.filter(project_id=pid).select_related("user").order_by("user__username")
    return [{**user_out(m.user), "role": m.role} for m in ms]


def int_param(request, name, default=None):
    raw = request.GET.get(name)
    if raw is None:
        return default
    try:
        v = int(raw)
    except ValueError:
        raise HttpError(400, f"Invalid {name}")
    if name != "reviewer_id" and v < 1:
        raise HttpError(400, f"Invalid {name}")
    return v


@api.get("/projects/{pid}/documents", response=List[DocumentOut])
def list_documents(request, pid: int, response: HttpResponse):
    membership(request, pid)
    g = request.GET
    qs = Document.objects.filter(project_id=pid).select_related("author", "reviewer")
    q = g.get("q", "").strip()
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(title__icontains=q))
    st = g.get("status")
    if st:
        if st not in STATUSES:
            raise HttpError(400, "Invalid status")
        qs = qs.filter(status=st)
    rid = int_param(request, "reviewer_id")
    if rid is not None:
        qs = qs.filter(reviewer_id=rid)
    if g.get("awaiting_my_review", "").lower() == "true":
        qs = qs.filter(status="in_review", reviewer=request.user)
    page = int_param(request, "page", 1)
    size = int_param(request, "page_size", 20)
    if size > 100:
        raise HttpError(400, "Invalid page_size")
    response["X-Total-Count"] = str(qs.count())
    response["Access-Control-Expose-Headers"] = "X-Total-Count"
    return [summary(d) for d in qs.order_by("-updated_at", "-id")[(page - 1) * size: page * size]]


@api.post("/projects/{pid}/documents", response={201: DocumentDetailOut})
def create_document(request, pid: int, data: DocumentIn):
    membership(request, pid)
    if not data.title.strip():
        raise HttpError(400, "Title must not be blank")
    with transaction.atomic():
        last = max((int(n[4:]) for n in Document.objects.filter(project_id=pid).values_list("number", flat=True)), default=0)
        d = Document.objects.create(project_id=pid, number=f"DOC-{last + 1:04d}", title=data.title,
                                    body=data.body, author=request.user)
    return 201, detail(d)


@api.get("/projects/{pid}/documents/{did}", response=DocumentDetailOut)
def get_document_view(request, pid: int, did: int):
    return detail(get_document(request, pid, did))


class ReviewIn(Schema):
    reviewer_id: int


class ApproveIn(Schema):
    comment: str = ""


class RejectIn(Schema):
    reason: str


def history_out(e):
    return {"id": e.id, "document_id": e.document_id, "actor": user_out(e.actor), "from_status": e.from_status,
            "to_status": e.to_status, "reason": e.reason, "created_at": iso(e.created_at)}


def transition(request, pid, did, allowed_from, to, may, reason="", pick_reviewer=None):
    """404 (via get_document), 403, 409, then status change and history row in one transaction."""
    get_document(request, pid, did)
    with transaction.atomic():
        d = Document.objects.select_for_update().select_related("author", "reviewer").get(id=did)
        if not may(d):
            raise HttpError(403, "Not allowed")
        if d.status not in allowed_from:
            raise HttpError(409, f"Cannot change status from {d.status} to {to}")
        if pick_reviewer:
            d.reviewer = pick_reviewer(d)
        ReviewEvent.objects.create(document=d, actor=request.user, from_status=d.status, to_status=to, reason=reason)
        d.status = to
        d.save()
    return detail(d)


@api.post("/projects/{pid}/documents/{did}/request-review", response=DocumentDetailOut)
def request_review(request, pid: int, did: int, data: ReviewIn):
    def pick(d):
        m = Membership.objects.filter(project_id=pid, user_id=data.reviewer_id, role="reviewer").select_related("user").first()
        if m is None or data.reviewer_id == d.author_id:
            raise HttpError(400, "Invalid reviewer")
        return m.user
    return transition(request, pid, did, ("draft", "rejected"), "in_review", lambda d: d.author_id == request.user.id,
                      pick_reviewer=pick)


@api.post("/projects/{pid}/documents/{did}/approve", response=DocumentDetailOut)
def approve(request, pid: int, did: int, data: ApproveIn = ApproveIn()):
    return transition(request, pid, did, ("in_review",), "approved", lambda d: d.reviewer_id == request.user.id,
                      reason=data.comment)


@api.post("/projects/{pid}/documents/{did}/reject", response=DocumentDetailOut)
def reject(request, pid: int, did: int, data: RejectIn):
    reason = data.reason.strip()
    if not reason:
        raise HttpError(400, "Reason is required")
    return transition(request, pid, did, ("in_review",), "rejected", lambda d: d.reviewer_id == request.user.id,
                      reason=reason)


@api.get("/projects/{pid}/documents/{did}/history")
def history(request, pid: int, did: int):
    get_document(request, pid, did)
    return [history_out(e) for e in ReviewEvent.objects.filter(document_id=did).select_related("actor").order_by("id")]


@api.get("/projects/{pid}/dashboard")
def dashboard(request, pid: int):
    membership(request, pid)
    docs = Document.objects.filter(project_id=pid)
    by = dict(docs.values_list("status").annotate(n=Count("id")))
    return {"total": docs.count(), **{s: by.get(s, 0) for s in STATUSES},
            "awaiting_my_review": docs.filter(status="in_review", reviewer=request.user).count()}
