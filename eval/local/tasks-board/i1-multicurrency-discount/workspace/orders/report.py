def format_money(money):
    sign = "-" if money.cents < 0 else ""
    whole, frac = divmod(abs(money.cents), 100)
    return "%s%d.%02d %s" % (sign, whole, frac, money.currency)


def total_line(total):
    return "Total: " + format_money(total)
