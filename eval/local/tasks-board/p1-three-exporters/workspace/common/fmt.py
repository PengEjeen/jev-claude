DELIMITER = ";"
DATE_FORMAT = "%d.%m.%Y"
EMPTY = "-"
KEY_FIELDS = ("id",)
THOUSANDS = "'"


def ordered(names):
    names = list(names)
    return [n for n in KEY_FIELDS if n in names] + sorted(n for n in names if n not in KEY_FIELDS)


def money(cents, currency):
    whole, frac = divmod(abs(cents), 100)
    digits = "{:,}".format(whole).replace(",", THOUSANDS)
    return "%s%s %s.%02d" % ("-" if cents < 0 else "", currency, digits, frac)


def date(d):
    return d.strftime(DATE_FORMAT)


def text(s):
    s = (s or "").strip()
    if not s:
        return EMPTY
    s = s.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n")
    if DELIMITER in s or '"' in s:
        s = '"%s"' % s.replace('"', '""')
    return s


def line(cells):
    return DELIMITER.join(cells)
