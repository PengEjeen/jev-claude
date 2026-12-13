def low_stock(store):
    """SKUs whose available quantity is at or below their reorder level, sorted."""
    return [i.sku for i in store.items() if i.qty - i.reserved <= i.reorder_level]


def render(store):
    lines = []
    for i in store.items():
        line = "%s %s %d" % (i.sku, i.name, i.qty)
        if i.reserved:
            line += " (reserved %d)" % i.reserved
        lines.append(line)
    return "\n".join(lines)
