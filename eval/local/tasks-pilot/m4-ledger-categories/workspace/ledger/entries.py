import re
from dataclasses import dataclass

from .money import parse_amount

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class Entry:
    date: str
    description: str
    cents: int


def parse_line(line):
    """Parse 'date,description,amount' into an Entry."""
    fields = [f.strip() for f in line.split(",")]
    if len(fields) != 3:
        raise ValueError("expected 3 fields, got %d" % len(fields))
    date, description, amount = fields
    if not _DATE.match(date):
        raise ValueError("bad date %r" % date)
    if not description:
        raise ValueError("empty description")
    return Entry(date, description, parse_amount(amount))


def parse_lines(text):
    """Parse every non-blank line of text."""
    return [parse_line(l) for l in text.splitlines() if l.strip()]
