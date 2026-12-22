import pytest
from django.core.management import call_command
from django.test import Client


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def seeded(db):
    call_command("seed_pmis")


@pytest.fixture
def login(seeded):
    def _login(username):
        c = Client()
        r = c.post("/api/auth/login", {"username": username, "password": "pass1234"}, content_type="application/json")
        assert r.status_code == 200
        return c
    return _login


@pytest.fixture
def pids(seeded):
    from core.models import Project
    return {p.name: p.id for p in Project.objects.all()}
