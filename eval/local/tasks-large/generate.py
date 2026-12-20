"""Deterministically generate the large Warehouse workspace (stdlib only).

    python3 eval/local/tasks-large/generate.py [OUT_DIR]

OUT_DIR defaults to w1-warehouse-currency/workspace next to this file. The output is the same
bytes on every run: hand-written key modules (the conventions the feature must follow) plus
seeded, templated bulk modules (plausible domain rules the agent has to read past).
"""
import random
import shutil
import sys
from pathlib import Path
from string import Template

SEED = 20260611
BULK_PIECES = 15  # pieces per bulk module; tune so each package stays above 80,000 characters
HERE = Path(__file__).resolve().parent
DEFAULT_OUT = HERE / "w1-warehouse-currency" / "workspace"

NOUNS = {
    "inventory": "bins lots suppliers cycle_counts reorder_points putaway slotting adjustments transfers receiving "
                 "labels zones pallets serials holds expiry abc_class replenishment audits barcodes locations".split(),
    "orders": "carts customers coupons allocations fulfillment holds priorities channels substitutions gift_wrap "
              "addresses notes splits backorders cancellations quotes promotions segments sla events amendments".split(),
    "billing": "ledgers payments credit_notes dunning tax_codes terms statements writeoffs reconciliation remittance "
               "refunds_log accounts cost_centers prepayments fees disputes schedules vat_ids receipts exports aging".split(),
    "shipping": "labels manifests zones tracking pickups customs packaging dims cutoffs holidays insurance "
                "address_check dispatch routes delivery_windows exceptions hazmat return_labels handoffs scans claims".split(),
    "returns": "authorizations inspections dispositions reasons warranties exchanges receiving_dock grading refurb scrap "
               "rma_labels windows fraud_checks credits vendor_claims notes queues restock_bins photos sla customers".split(),
    "reporting": "exports schedules dashboards kpis filters pivots snapshots csv_writer scorecards forecasts trends "
                 "anomalies rollups calendars recipients templates thresholds audits labels pagination caches".split(),
}
ADJ = ("active standard priority legacy regional seasonal bulk partial manual strict relaxed audited pending "
       "primary secondary tentative verified provisional nightly weekly routine urgent flagged archived").split()
FIELDS = ("weight volume count height width depth quantity limit score rank age span retries capacity "
          "level margin offset ratio window quota budget density velocity").split()
LABELS = ("low mid high peak base extra light heavy rush slow fast calm busy quiet bulk thin wide").split()
CHARS = ("A-Z", "0-9", "A-Z0-9", "A-F0-9")
STEMS = ("check", "gate", "limit", "plan", "rule", "scan", "slot", "tally", "trace", "audit", "match", "route")

COMMON = '"""$doc"""\nimport datetime\nimport re\n\n'


def fill(text, **kw):
    return Template(text).substitute(**kw)


def t_tier(r, fn, noun, const, **_):
    limits = sorted(r.sample(range(5, 900), 4))
    tiers = repr(tuple(zip(limits, r.sample(LABELS, 4))))
    return fill('''${const} = ${tiers}


def ${fn}(value):
    """Return the ${adj} band for a ${noun} ${field}.

    Bands are checked in ascending order; a value above the last limit
    falls into the final band.
    """
    if value < 0:
        raise ValueError("${fn}: negative value %r" % (value,))
    for limit, label in ${const}:
        if value <= limit:
            return label
    return ${const}[-1][1]
''', fn=fn, noun=noun, const=const, tiers=tiers, adj=r.choice(ADJ), field=r.choice(FIELDS))


def t_regex(r, fn, noun, const, **_):
    prefix = "".join(r.choice("ABCDEFGHJKLMNPRSTW") for _ in range(r.randint(2, 3)))
    lo = r.randint(3, 6)
    return fill('''_${const}_RE = re.compile(r"^${prefix}-[${chars}]{${lo},${hi}}$$")


def ${fn}(code):
    """Validate a ${noun} ${what} code (${prefix}-XXXX) and return it upper-cased."""
    if not isinstance(code, str):
        raise TypeError("${fn}: code must be text, got %s" % type(code).__name__)
    cleaned = code.strip().upper()
    if not _${const}_RE.match(cleaned):
        raise ValueError("${fn}: malformed code %r" % (code,))
    return cleaned
''', fn=fn, noun=noun, const=const, prefix=prefix, chars=r.choice(CHARS), lo=lo, hi=lo + r.randint(2, 6),
        what=r.choice(ADJ))


def t_checksum(r, fn, noun, const, **_):
    weights = tuple(r.randint(1, 9) for _ in range(r.randint(4, 7)))
    return fill('''_${const}_WEIGHTS = ${weights}


def ${fn}(digits):
    """Compute the mod-${mod} check digit for a ${noun} reference."""
    if not digits or not digits.isdigit():
        raise ValueError("${fn}: digits required, got %r" % (digits,))
    total = 0
    for index, char in enumerate(digits):
        total += int(char) * _${const}_WEIGHTS[index % len(_${const}_WEIGHTS)]
    return total % ${mod}


def ${fn}_ok(reference):
    """Return True when the last character of ${noun} reference matches its check digit."""
    body, check = reference[:-1], reference[-1:]
    return bool(body) and check.isdigit() and ${fn}(body) == int(check)
''', fn=fn, noun=noun, const=const, weights=weights, mod=r.choice((7, 9, 10)))


def t_state(r, fn, noun, const, **_):
    states = r.sample(LABELS, 5)
    table = {s: tuple(r.sample(states[i + 1:], r.randint(1, len(states) - i - 1))) if i < 4 else ()
             for i, s in enumerate(states)}
    return fill('''${const} = ${table}


def ${fn}_allowed(current, target):
    """Return True when a ${noun} may move from ${adj} state current to target."""
    return target in ${const}.get(current, ())


def ${fn}_advance(current, target):
    """Move a ${noun} to target or raise ValueError for a forbidden step."""
    if not ${fn}_allowed(current, target):
        raise ValueError("${fn}: cannot go from %s to %s" % (current, target))
    return target


def ${fn}_terminal():
    """List the states of the ${noun} flow that have no outgoing step."""
    return sorted(state for state, nxt in ${const}.items() if not nxt)
''', fn=fn, noun=noun, const=const, table=repr(table), adj=r.choice(ADJ))


def t_window(r, fn, noun, const, **_):
    return fill('''def ${fn}(start, end, now=None):
    """Return True when now falls inside the ${noun} ${adj} window.

    The window is padded by ${days} day(s) on both sides.
    """
    now = now or datetime.datetime(2026, 1, 1)
    if end < start:
        raise ValueError("${fn}: window ends before it starts")
    grace = datetime.timedelta(days=${days})
    return start - grace <= now <= end + grace


def ${fn}_days_left(end, now):
    """Whole days left before a ${noun} window closes, never below zero."""
    return max(0, (end - now).days)
''', fn=fn, noun=noun, days=r.randint(1, 6), adj=r.choice(ADJ))


def t_norm(r, fn, noun, const, **_):
    pairs = tuple((a, b) for a, b in zip(r.sample(["&", "#", "/", "_", "--", "  ", "~"], 3),
                                          r.sample([" and ", " no ", "-", " ", "+"], 3)))
    return fill('''_${const}_REPLACEMENTS = ${pairs}


def ${fn}(text):
    """Normalize a free-text ${noun} label: trim, collapse spaces, apply replacements."""
    if text is None:
        return ""
    out = " ".join(str(text).split())
    for old, new in _${const}_REPLACEMENTS:
        out = out.replace(old, new)
    return out.strip("${strip}")[:${maxlen}]
''', fn=fn, noun=noun, const=const, pairs=repr(pairs), strip=r.choice(".-_ ,"), maxlen=r.randint(24, 64))


def t_score(r, fn, noun, const, **_):
    weights = {f: r.randint(1, 9) for f in r.sample(FIELDS, 4)}
    return fill('''_${const}_WEIGHTS = ${weights}


def ${fn}(record):
    """Weighted ${noun} ${field} score clamped to 0..${cap}."""
    total = 0
    for key, weight in _${const}_WEIGHTS.items():
        value = record.get(key, 0)
        if not isinstance(value, (int, float)):
            raise TypeError("${fn}: %s must be numeric" % key)
        total += weight * value
    return max(0, min(${cap}, int(total)))
''', fn=fn, noun=noun, const=const, weights=repr(weights), field=r.choice(FIELDS), cap=r.choice((50, 100, 250, 999)))


def t_format(r, fn, noun, const, **_):
    return fill('''def ${fn}(record):
    """Render one ${noun} row as a fixed-width text line."""
    name = str(record.get("name", ""))[:${w1}]
    return "%-${w1}s %${w2}d %s" % (name, int(record.get("count", 0)), record.get("note") or "-")
''', fn=fn, noun=noun, w1=r.randint(8, 20), w2=r.randint(3, 7))


def t_parse(r, fn, noun, const, **_):
    return fill('''_${const}_KEYS = ${keys}


def ${fn}(text):
    """Parse 'key=value;key=value' ${noun} settings; unknown keys are rejected."""
    result = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in _${const}_KEYS:
            raise ValueError("${fn}: bad setting %r" % part)
        result[key] = value.strip()
    return result
''', fn=fn, noun=noun, const=const, keys=repr(tuple(r.sample(FIELDS, 4))))


def t_bucket(r, fn, noun, const, **_):
    return fill('''def ${fn}(rows, key="${key}"):
    """Group ${noun} rows by ${key} and count them, most frequent first."""
    counts = {}
    for row in rows:
        counts[row.get(key)] = counts.get(row.get(key), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))
''', fn=fn, noun=noun, key=r.choice(FIELDS))


def t_class(r, fn, noun, const, **_):
    a, b = r.sample(FIELDS, 2)
    cls = "".join(p.title() for p in fn.split("_"))
    return fill('''class ${cls}(object):
    """A ${noun} record with ${a} and ${b} limits."""

    MAX_${A} = ${limit}

    def __init__(self, ident, ${a}, ${b}=0):
        if not ident:
            raise ValueError("${cls} needs an ident")
        if not 0 <= ${a} <= self.MAX_${A}:
            raise ValueError("${cls} ${a} out of range: %r" % (${a},))
        self.ident = ident
        self.${a} = ${a}
        self.${b} = ${b}

    def to_dict(self):
        return {"ident": self.ident, "${a}": self.${a}, "${b}": self.${b}}

    def is_over(self):
        """True when ${b} exceeds ${mult}x the ${a}."""
        return self.${b} > self.${a} * ${mult}

    def __repr__(self):
        return "${cls}(%r, ${a}=%r)" % (self.ident, self.${a})
''', cls=cls, noun=noun, a=a, b=b, A=a.upper(), limit=r.choice((100, 500, 1000, 5000)), mult=r.randint(2, 5))


TEMPLATES = (t_tier, t_regex, t_checksum, t_state, t_window, t_norm, t_score, t_format, t_parse, t_bucket, t_class)


def bulk_module(rng, package, noun):
    used, parts = set(), []
    for i in range(BULK_PIECES):
        template = TEMPLATES[(i + rng.randrange(len(TEMPLATES))) % len(TEMPLATES)]
        while True:
            fn = "%s_%s_%s" % (rng.choice(STEMS), rng.choice(ADJ), template.__name__[2:])
            if fn not in used:
                used.add(fn)
                break
        parts.append(template(rng, fn, noun.replace("_", " "), fn.upper()))
    doc = "%s %s rules: validators, bands and small helpers." % (package.title(), noun.replace("_", " "))
    return fill(COMMON, doc=doc) + "\n\n".join(parts)


# ---------------------------------------------------------------- hand-written key modules

KEY = {}

KEY["warehouse/core/money.py"] = '''"""Integer money helpers. Every amount in the app is an int of USD cents."""
from decimal import Decimal, ROUND_HALF_UP


def round_half_up(numerator, denominator):
    """Divide two non-negative ints, rounding halves up."""
    if denominator <= 0 or numerator < 0:
        raise ValueError("round_half_up needs numerator >= 0 and denominator > 0")
    return (2 * numerator + denominator) // (2 * denominator)


def bps_of(amount_cents, bps, rounding=ROUND_HALF_UP):
    """amount * bps / 10000 as int cents using the given decimal rounding mode."""
    return int((Decimal(amount_cents) * bps / 10000).quantize(Decimal(1), rounding=rounding))


def format_usd(cents):
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(cents), 100)
    return "%s$%s.%02d" % (sign, format(whole, ","), frac)
'''

KEY["warehouse/core/models.py"] = '''"""Plain data shapes shared by the domain packages."""
from dataclasses import dataclass, field


@dataclass
class Sku:
    code: str
    name: str
    unit_cost_cents: int
    unit_price_cents: int
    weight_g: int = 500
    tags: list = field(default_factory=list)


@dataclass
class Address:
    name: str
    line1: str
    city: str
    country: str = "US"
'''

KEY["warehouse/core/cli.py"] = '''"""Command line entry: python3 -m warehouse.core.cli <command> [json]."""
import json
import sys

from warehouse.billing.invoice import build_invoice
from warehouse.inventory.valuation import stock_value_cents
from warehouse.orders.pricing import price_order
from warehouse.reporting.sales_report import render_sales_report
from warehouse.returns.fees import restocking_fee_cents
from warehouse.shipping.rates import quote_cents

COMMANDS = {
    "stock-value": lambda a: stock_value_cents(a["items"]),
    "price-order": lambda a: price_order(a["lines"]),
    "invoice": lambda a: build_invoice(a["lines"]),
    "ship-quote": lambda a: quote_cents(a["carrier"], a["weight_g"]),
    "restock-fee": lambda a: restocking_fee_cents(a["reason"], a["gross_cents"]),
    "sales-report": lambda a: render_sales_report(a["rows"]),
}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in COMMANDS:
        print("usage: cli <%s> [json-args]" % "|".join(sorted(COMMANDS)), file=sys.stderr)
        return 2
    args = json.loads(argv[1]) if len(argv) > 1 else {}
    result = COMMANDS[argv[0]](args)
    print(result if isinstance(result, str) else json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

KEY["warehouse/inventory/valuation.py"] = '''"""Stock valuation at cost. Amounts are USD cents."""
from warehouse.core.money import round_half_up

EXPIRY_WRITE_DOWN_DAYS = 30
EXPIRY_WRITE_DOWN_BPS = 2500
EXCLUDED_STATUSES = ("quarantine", "damaged")


def is_valuable(item):
    """Only sellable positive stock counts towards valuation."""
    return item["qty"] > 0 and item.get("status", "ok") not in EXCLUDED_STATUSES


def line_value_cents(item):
    """qty x unit cost, written down 25% when the lot expires in under 30 days."""
    gross = item["qty"] * item["unit_cost_cents"]
    days = item.get("expiry_days")
    if days is not None and days < EXPIRY_WRITE_DOWN_DAYS:
        gross -= round_half_up(gross * EXPIRY_WRITE_DOWN_BPS, 10000)
    return gross


def stock_value_cents(items):
    return sum(line_value_cents(item) for item in items if is_valuable(item))
'''

KEY["warehouse/orders/pricing.py"] = '''"""Order pricing. Amounts are USD cents."""
from warehouse.core.money import round_half_up

# (inclusive upper bound of the USD subtotal, discount in basis points)
DISCOUNT_TIERS = ((50000, 0), (200000, 300), (1000000, 600), (None, 900))


def line_total_cents(line):
    return line["qty"] * line["unit_price_cents"]


def discount_bps(subtotal_cents):
    for bound, bps in DISCOUNT_TIERS:
        if bound is None or subtotal_cents <= bound:
            return bps


def price_order(lines):
    subtotal = sum(line_total_cents(line) for line in lines)
    discount = round_half_up(subtotal * discount_bps(subtotal), 10000)
    return {"subtotal_cents": subtotal, "discount_cents": discount, "total_cents": subtotal - discount}
'''

KEY["warehouse/billing/rounding.py"] = '''"""Billing rounding policy: finance books tax with banker's rounding."""
from decimal import Decimal, ROUND_HALF_EVEN

TAX_ROUNDING = ROUND_HALF_EVEN


def tax_cents(net_cents, tax_bps):
    """Tax on one invoice line, rounded half to even (never summed first)."""
    return int((Decimal(net_cents) * tax_bps / 10000).quantize(Decimal(1), rounding=TAX_ROUNDING))
'''

KEY["warehouse/billing/invoice.py"] = '''"""Invoice assembly. Amounts are USD cents."""
from warehouse.billing.rounding import tax_cents


def build_invoice(lines):
    out, net_total, tax_total = [], 0, 0
    for line in lines:
        net = line["qty"] * line["unit_price_cents"]
        tax = tax_cents(net, line.get("tax_bps", 0))
        out.append({"sku": line["sku"], "net_cents": net, "tax_cents": tax})
        net_total += net
        tax_total += tax
    return {"lines": out, "net_total_cents": net_total, "tax_total_cents": tax_total,
            "total_cents": net_total + tax_total}
'''

CARRIERS = {
    "swiftline": ("((500, 450), (2000, 790), (10000, 1490), (None, 2990))", 800, None),
    "northfreight": ("((1000, 620), (5000, 1180), (20000, 2450), (None, 4900))", 1150, None),
    "aeroparcel": ("((250, 990), (1000, 1650), (5000, 3100), (None, 6200))", 500, None),
    "harborline": ("((2000, 540), (8000, 960), (25000, 1900), (None, 3800))", 1500, None),
    "kpost": ("((500, 380), (2000, 690), (10000, 1290), (None, 2590))", 700,
              "((500, 4800), (2000, 8900), (10000, 16500), (None, 33000))"),
}
for _cid, (_table, _fuel, _native) in CARRIERS.items():
    _body = '"""Carrier %s: weight brackets are (max grams or None, fee in USD cents)."""\n\n' % _cid
    _body += "TABLE = %s\nFUEL_BPS = %d\n" % (_table, _fuel)
    if _native:
        _body += "\n# Native KRW table (whole won) used when the customer is billed in KRW.\n"
        _body += 'NATIVE_TABLES = {"KRW": %s}\n' % _native
    KEY["warehouse/shipping/carriers/%s.py" % _cid] = _body
KEY["warehouse/shipping/carriers/__init__.py"] = '"""One module per carrier."""\n'

KEY["warehouse/shipping/rates.py"] = '''"""Carrier rate quotes. Amounts are USD cents unless a carrier publishes a native table."""
import importlib

from warehouse.core.money import round_half_up

CARRIER_IDS = ("swiftline", "northfreight", "aeroparcel", "harborline", "kpost")


def load_carrier(carrier_id):
    if carrier_id not in CARRIER_IDS:
        raise ValueError("unknown carrier %r" % (carrier_id,))
    return importlib.import_module("warehouse.shipping.carriers." + carrier_id)


def bracket_fee(table, weight_g):
    if weight_g <= 0:
        raise ValueError("weight must be positive")
    for limit, fee in table:
        if limit is None or weight_g <= limit:
            return fee


def fuel_surcharge(base, fuel_bps):
    return round_half_up(base * fuel_bps, 10000)


def quote_cents(carrier_id, weight_g):
    carrier = load_carrier(carrier_id)
    base = bracket_fee(carrier.TABLE, weight_g)
    return base + fuel_surcharge(base, carrier.FUEL_BPS)
'''

KEY["warehouse/returns/fees.py"] = '''"""Restocking fees. Amounts are USD cents."""
from warehouse.core.money import round_half_up

# reason -> (fee in bps of the gross, minimum fee, maximum fee). bps 0 means no fee at all.
RESTOCK_RULES = {
    "unwanted": (1500, 300, 5000),
    "wrong_size": (1000, 250, 3000),
    "defective": (0, 0, 0),
    "damaged_in_transit": (0, 0, 0),
    "late_delivery": (500, 150, 1500),
}


def restocking_fee_cents(reason, gross_cents):
    """Percentage fee clamped to [minimum, maximum] and never above the gross itself."""
    if reason not in RESTOCK_RULES:
        raise ValueError("unknown return reason %r" % (reason,))
    bps, minimum, maximum = RESTOCK_RULES[reason]
    if bps == 0:
        return 0
    fee = round_half_up(gross_cents * bps, 10000)
    return min(gross_cents, max(minimum, min(maximum, fee)))
'''

KEY["warehouse/reporting/columns.py"] = '''"""Column layout of the text sales report."""
DAY_WIDTH = 10
REGION_WIDTH = 12
AMOUNT_WIDTH = 16


def format_amount_col(cents):
    """USD cents as 1,234.50 (thousands separator, two decimals)."""
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(cents), 100)
    return "%s%s.%02d" % (sign, format(whole, ","), frac)


def line(day, region, amount):
    return "%-*s %-*s %*s" % (DAY_WIDTH, day, REGION_WIDTH, region, AMOUNT_WIDTH, amount)
'''

KEY["warehouse/reporting/sales_report.py"] = '''"""Plain-text sales report. Rows: {"day", "region", "amount_cents"} in USD cents."""
from warehouse.reporting.columns import format_amount_col, line


def render_sales_report(rows):
    ordered = sorted(rows, key=lambda row: (row["day"], row["region"]))
    head = line("DAY", "REGION", "AMOUNT (USD)")
    out = [head, "-" * len(head)]
    out += [line(r["day"], r["region"], format_amount_col(r["amount_cents"])) for r in ordered]
    out.append("-" * len(head))
    out.append(line("TOTAL", "", format_amount_col(sum(r["amount_cents"] for r in ordered))))
    return "\\n".join(out)
'''

WORKSPACE_README = """# Warehouse

Internal warehouse toolkit (Python 3.9+, standard library only). All money in the app is an integer
number of USD cents. Six domain packages sit next to a small shared core:

- `warehouse/core` shared models, money helpers and the command line entry
- `warehouse/inventory`, `orders`, `billing`, `shipping`, `returns`, `reporting`

Run the tests with `python3 -m unittest discover -s tests -t .`.
"""

TEST_IMPORT_ALL = '''import importlib
import pkgutil
import unittest

import warehouse


class ImportAll(unittest.TestCase):
    def test_every_module_imports(self):
        names = [m.name for m in pkgutil.walk_packages(warehouse.__path__, "warehouse.")]
        self.assertGreater(len(names), 120)
        for name in names:
            importlib.import_module(name)
'''

TEST_BASICS = '''import unittest

from warehouse.billing.invoice import build_invoice
from warehouse.core import cli
from warehouse.inventory.valuation import stock_value_cents
from warehouse.orders.pricing import price_order
from warehouse.reporting.sales_report import render_sales_report
from warehouse.returns.fees import restocking_fee_cents
from warehouse.shipping.rates import quote_cents


class Basics(unittest.TestCase):
    def test_inventory(self):
        items = [{"qty": 2, "unit_cost_cents": 500}, {"qty": 1, "unit_cost_cents": 900, "status": "damaged"}]
        self.assertEqual(stock_value_cents(items), 1000)

    def test_orders(self):
        total = price_order([{"qty": 1, "unit_price_cents": 100000}])
        self.assertEqual(total, {"subtotal_cents": 100000, "discount_cents": 3000, "total_cents": 97000})

    def test_billing(self):
        invoice = build_invoice([{"sku": "A", "qty": 1, "unit_price_cents": 25, "tax_bps": 1000}])
        self.assertEqual(invoice["tax_total_cents"], 2)

    def test_shipping(self):
        self.assertEqual(quote_cents("swiftline", 400), 486)

    def test_returns(self):
        self.assertEqual(restocking_fee_cents("unwanted", 1000), 300)

    def test_reporting(self):
        text = render_sales_report([{"day": "2026-01-02", "region": "east", "amount_cents": 123456}])
        self.assertIn("1,234.56", text.splitlines()[-1])

    def test_cli(self):
        self.assertEqual(cli.main(["ship-quote", '{"carrier": "kpost", "weight_g": 100}']), 0)
'''


def write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def generate(out):
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    rng = random.Random(SEED)
    write(out, "README.md", WORKSPACE_README)
    write(out, "warehouse/__init__.py", '"""Warehouse toolkit."""\n')
    write(out, "warehouse/core/__init__.py", '"""Shared core: models, money, CLI."""\n')
    write(out, "tests/__init__.py", "")
    write(out, "tests/test_import_all.py", TEST_IMPORT_ALL)
    write(out, "tests/test_basics.py", TEST_BASICS)
    for package, nouns in NOUNS.items():
        write(out, "warehouse/%s/__init__.py" % package, '"""The %s domain."""\n' % package)
        for noun in nouns:
            write(out, "warehouse/%s/%s.py" % (package, noun), bulk_module(rng, package, noun))
    for rel, text in KEY.items():
        write(out, rel, text)


if __name__ == "__main__":
    generate(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT)
