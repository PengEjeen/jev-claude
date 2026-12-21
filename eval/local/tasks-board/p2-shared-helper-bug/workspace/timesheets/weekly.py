from util.dates import week_start


def hours_per_week(entries):
    totals = {}
    for entry in entries:
        key = week_start(entry["day"])
        totals[key] = totals.get(key, 0) + entry["hours"]
    return totals


def busiest_week(entries):
    totals = hours_per_week(entries)
    if not totals:
        return None
    return max(sorted(totals), key=lambda k: totals[k])
