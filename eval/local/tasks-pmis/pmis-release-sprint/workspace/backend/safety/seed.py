from datetime import date

from .models import Finding, Inspection

# (title, date, inspector, [(description, severity)])
PLAN = {
    "Apollo": [("Site walk", date(2026, 3, 6), "alice", [("Missing guardrail at stair opening", "high"), ("Loose cables on level 1", "low")]),
               ("Scaffold inspection", date(2026, 3, 13), "bob", [("Scaffold tags out of date", "medium")])],
    "Borealis": [("Pre-start check", date(2026, 4, 8), "erin", [("Fire extinguisher not mounted", "medium"), ("Open trench without barrier", "high")]),
                 ("Housekeeping round", date(2026, 4, 15), "carol", [("Debris blocking exit route", "low")])],
}


def seed(users, projects):
    for name, inspections in PLAN.items():
        p = projects[name]
        n = 0
        for title, day, who, findings in inspections:
            ins, _ = Inspection.objects.get_or_create(project=p, title=title, defaults={"inspected_on": day, "inspector": users[who]})
            for desc, sev in findings:
                n += 1
                Finding.objects.get_or_create(project=p, number=f"FND-{n:04d}", defaults={"inspection": ins, "description": desc, "severity": sev})
