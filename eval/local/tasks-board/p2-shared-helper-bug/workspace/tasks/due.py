from util import dates


def due_this_week(tasks, today):
    hits = [t for t in tasks if dates.same_week(t["due"], today)]
    return [t["name"] for t in sorted(hits, key=lambda t: (t["due"], t["name"]))]


def overdue(tasks, today):
    hits = [t for t in tasks if t["due"] < today]
    return [t["name"] for t in sorted(hits, key=lambda t: (t["due"], t["name"]))]
