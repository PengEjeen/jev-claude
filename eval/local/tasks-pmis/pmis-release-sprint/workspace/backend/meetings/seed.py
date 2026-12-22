from datetime import date

from .models import Meeting

PLAN = {
    "Apollo": [("Kickoff meeting", date(2026, 3, 2), "alice", "Scope, roles and reporting cadence agreed."),
               ("Coordination meeting", date(2026, 3, 9), "bob", "Foundation sequence reviewed; crane booking pending."),
               ("Design review", date(2026, 3, 16), "carol", "Rebar detail comments resolved.")],
    "Borealis": [("Project start", date(2026, 4, 1), "erin", "Survey schedule confirmed."),
                 ("Vendor review", date(2026, 4, 8), "dave", "Two vendors shortlisted."),
                 ("Safety briefing", date(2026, 4, 15), "carol", "Site rules and permits explained.")],
}


def seed(users, projects):
    for name, rows in PLAN.items():
        for title, day, who, body in rows:
            Meeting.objects.get_or_create(project=projects[name], title=title, held_on=day,
                                          defaults={"body": body, "author": users[who]})
