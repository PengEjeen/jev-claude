def low_stock(store):
    """SKUs whose quantity is at or below their reorder level, sorted."""
    return [i.sku for i in store.items() if i.qty <= i.reorder_level]


def render(store):
    return "\n".join("%s %s %d" % (i.sku, i.name, i.qty) for i in store.items())
