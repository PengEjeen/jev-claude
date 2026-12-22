from typing import List, Optional

from django.contrib.auth import authenticate, login, logout
from django.db import transaction
from django.http import HttpResponse
from ninja import NinjaAPI, Schema
from ninja.errors import AuthenticationError, HttpError, ValidationError
from pydantic import Field

from .models import Document, Membership, Project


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
    created_at: str
    updated_at: str


class DocumentDetailOut(DocumentOut):
    project_id: int
    body: str


def iso(dt):
    return dt.isoformat().replace("+00:00", "Z")


def summary(d):
    return {"id": d.id, "number": d.number, "title": d.title, "author": user_out(d.author),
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
    d = Document.objects.select_related("author").filter(project_id=pid, id=did).first()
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


@api.get("/projects/{pid}/documents", response=List[DocumentOut])
def list_documents(request, pid: int):
    membership(request, pid)
    return [summary(d) for d in Document.objects.filter(project_id=pid).select_related("author").order_by("id")]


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
