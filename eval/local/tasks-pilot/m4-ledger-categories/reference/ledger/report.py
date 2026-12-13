from .money import format_cents
from .summary import UNCATEGORIZED, balance, by_category


def render(entries):
    entries = list(entries)
    lines = ["%s %-12s %9s" % (e.date, e.description, format_cents(e.cents)) for e in entries]
    lines.append("Balance: %s" % format_cents(balance(entries)))
    if any(getattr(e, "category", None) for e in entries):
        totals = by_category(entries)
        lines.append("By category:")
        names = sorted(k for k in totals if k != UNCATEGORIZED)
        if UNCATEGORIZED in totals:
            names.append(UNCATEGORIZED)
        lines.extend("  %s: %s" % (k, format_cents(totals[k])) for k in names)
    return "\n".join(lines)
