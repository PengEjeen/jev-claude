from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from edms.models import Document, Membership, Project

User = get_user_model()


class Command(BaseCommand):
    help = "Create demo users, projects and documents (idempotent)."

    def handle(self, *args, **opts):
        users = {}
        for n in ["alice", "bob", "carol", "dave", "erin"]:
            u, created = User.objects.get_or_create(username=n, defaults={"first_name": n.capitalize()})
            if created:
                u.set_password("pass1234")
                u.save()
            users[n] = u
        plan = {
            "Apollo": ({"alice": "member", "bob": "reviewer", "carol": "reviewer", "dave": "member"},
                       [("Launch plan", "alice"), ("Budget notes", "dave"), ("Risk register", "alice")]),
            "Borealis": ({"erin": "member", "carol": "reviewer", "dave": "member"},
                         [("Site survey", "erin"), ("Vendor list", "dave")]),
        }
        for name, (members, docs) in plan.items():
            p, _ = Project.objects.get_or_create(name=name)
            for u, role in members.items():
                Membership.objects.get_or_create(project=p, user=users[u], defaults={"role": role})
            for i, (title, author) in enumerate(docs, 1):
                Document.objects.get_or_create(project=p, number=f"DOC-{i:04d}", defaults={
                    "title": title, "body": f"{title} body text.", "author": users[author]})
