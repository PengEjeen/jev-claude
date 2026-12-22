"""CSV parsing and per-row validation for the activity import (no database writes here)."""
import csv
import io
import re
from datetime import date

from ninja.errors import HttpError

HEADER = ["code", "name", "start_date", "end_date", "progress"]
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_INT = re.compile(r"-?\d+")


def _date(value):
    if _DATE.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    return None


def parse(raw: bytes):
    """Returns [(line, [cells])] for the data rows; 400 for an unreadable file, a wrong header or no data rows."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HttpError(400, "File must be UTF-8 encoded")
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = next(reader)
    except StopIteration:
        raise HttpError(400, "File is empty")
    except csv.Error:
        raise HttpError(400, "File is not valid CSV")
    if header != HEADER:
        raise HttpError(400, "Header must be exactly: " + ",".join(HEADER))
    rows = []
    try:
        for cells in reader:
            if cells:  # skip blank lines
                rows.append((reader.line_num, [c.strip() for c in cells]))
    except csv.Error:
        raise HttpError(400, "File is not valid CSV")
    if not rows:
        raise HttpError(400, "File has no data rows")
    return rows


def validate(rows, existing_codes):
    """Row objects with action and errors, in file order."""
    seen, out = set(), []
    for line, cells in rows:
        cells = (cells + [""] * 5)[: max(5, len(cells))]
        code, name, start_s, end_s, prog_s = cells[:5]
        errors = []
        if len(cells) > 5:
            errors.append("progress: unexpected extra column")
        if not code:
            errors.append("code: must not be empty")
        elif len(code) > 30:
            errors.append("code: must be at most 30 characters")
        elif code in seen:
            errors.append("code: duplicate of an earlier row")
        if code:
            seen.add(code)
        if not name:
            errors.append("name: must not be empty")
        elif len(name) > 200:
            errors.append("name: must be at most 200 characters")
        start, end = _date(start_s), _date(end_s)
        if start is None:
            errors.append("start_date: must be a valid YYYY-MM-DD date")
        if end is None:
            errors.append("end_date: must be a valid YYYY-MM-DD date")
        if start and end and end < start:
            errors.append("end_date: must not be before start_date")
        progress = prog_s
        if not _INT.fullmatch(prog_s):
            errors.append("progress: must be an integer from 0 to 100")
        else:
            progress = int(prog_s)
            if not 0 <= progress <= 100:
                errors.append("progress: must be an integer from 0 to 100")
        action = "error" if errors else ("update" if code in existing_codes else "create")
        out.append({"line": line, "code": code, "name": name, "start_date": start_s, "end_date": end_s,
                    "progress": progress, "action": action, "errors": errors})
    return out
