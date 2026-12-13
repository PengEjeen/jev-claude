from .money import format_cents
from .summary import balance


def render(entries):
    lines = ["%s %-12s %9s" % (e.date, e.description, format_cents(e.cents)) for e in entries]
    lines.append("Balance: %s" % format_cents(balance(entries)))
    return "\n".join(lines)
