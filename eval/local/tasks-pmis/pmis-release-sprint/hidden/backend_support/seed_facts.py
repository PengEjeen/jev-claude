"""Dump user/project ids after seed_pmis. Usage: seed_facts.py <out.json> (DJANGO_SETTINGS_MODULE=hidden_settings)."""
import json
import sys

import django

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402

from core.models import Project  # noqa: E402

out = {"users": {u.username: u.id for u in get_user_model().objects.all()},
       "projects": {p.name: p.id for p in Project.objects.all()}}
json.dump(out, open(sys.argv[1], "w"))
