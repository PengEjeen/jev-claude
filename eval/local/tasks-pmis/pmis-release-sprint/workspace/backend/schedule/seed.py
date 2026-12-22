from datetime import date

from .models import Activity

PLAN = {
    "Apollo": [("A-100", "Site mobilization", date(2026, 3, 2), date(2026, 3, 20), 100),
               ("A-200", "Foundation works", date(2026, 3, 23), date(2026, 5, 15), 60),
               ("A-300", "Structural frame", date(2026, 5, 18), date(2026, 8, 28), 0)],
    "Borealis": [("B-100", "Survey and design", date(2026, 4, 1), date(2026, 4, 30), 80),
                 ("B-200", "Procurement", date(2026, 5, 4), date(2026, 6, 12), 25),
                 ("B-300", "Installation", date(2026, 6, 15), date(2026, 9, 11), 0)],
}


def seed(users, projects):
    for name, rows in PLAN.items():
        for code, aname, start, end, progress in rows:
            Activity.objects.get_or_create(project=projects[name], code=code, defaults={
                "name": aname, "start_date": start, "end_date": end, "progress": progress})
