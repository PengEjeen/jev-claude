def balance(entries):
    return sum(e.cents for e in entries)


def by_month(entries):
    """{'YYYY-MM': total cents}, keys in ascending order."""
    totals = {}
    for e in entries:
        key = e.date[:7]
        totals[key] = totals.get(key, 0) + e.cents
    return dict(sorted(totals.items()))


UNCATEGORIZED = "uncategorized"


def by_category(entries):
    """{category: total cents}; entries without a category count as 'uncategorized'."""
    totals = {}
    for e in entries:
        key = getattr(e, "category", None) or UNCATEGORIZED
        totals[key] = totals.get(key, 0) + e.cents
    return totals
