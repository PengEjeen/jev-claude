from django.contrib.auth import authenticate, login, logout
from ninja import Router, Schema
from ninja.errors import HttpError

from . import services
from .access import get_project_or_404
from .utils import user_out

router = Router()


class LoginIn(Schema):
    username: str
    password: str


@router.post("/auth/login", auth=None, response=dict)
def login_view(request, data: LoginIn):
    user = authenticate(request, username=data.username, password=data.password)
    if user is None:
        raise HttpError(401, "Invalid credentials")
    login(request, user)
    return user_out(user)


@router.post("/auth/logout", auth=None, response={204: None})
def logout_view(request):
    logout(request)
    return 204, None


@router.get("/auth/me", response=dict)
def me(request):
    return user_out(request.user)


@router.get("/projects", response=list)
def projects(request):
    return services.projects_of(request.user)


@router.get("/projects/{pid}/members", response=list)
def members(request, pid: int):
    get_project_or_404(request, pid)
    return services.members_of(pid)
