import importlib

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from core.models import Membership, Project

User = get_user_model()
PROJECTS = {
    "Apollo": {"alice": "manager", "bob": "member", "carol": "member", "dave": "member"},
    "Borealis": {"erin": "manager", "carol": "member", "dave": "member"},
}


class Command(BaseCommand):
    help = "Create demo users, projects and module data (idempotent). Each app may provide <app>/seed.py with seed(users, projects)."

    def handle(self, *args, **opts):
        users = {}
        for n in ["alice", "bob", "carol", "dave", "erin"]:
            u, created = User.objects.get_or_create(username=n, defaults={"first_name": n.capitalize()})
            if created:
                u.set_password("pass1234")
                u.save()
            users[n] = u
        projects = {}
        for name, members in PROJECTS.items():
            p, _ = Project.objects.get_or_create(name=name)
            projects[name] = p
            for u, role in members.items():
                Membership.objects.get_or_create(project=p, user=users[u], defaults={"role": role})
        for cfg in apps.get_app_configs():
            try:
                mod = importlib.import_module(f"{cfg.name}.seed")
            except ModuleNotFoundError as e:
                if e.name != f"{cfg.name}.seed":
                    raise
                continue
            mod.seed(users, projects)
