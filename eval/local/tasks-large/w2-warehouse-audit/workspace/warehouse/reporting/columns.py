"""Column layout of the text sales report."""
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
