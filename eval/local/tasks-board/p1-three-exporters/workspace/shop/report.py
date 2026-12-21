from common import fmt


def order_line(order):
    return fmt.line([
        str(order.id),
        fmt.date(order.placed_on),
        fmt.money(order.total_cents, order.currency),
        fmt.text(order.customer),
    ])


def order_lines(store):
    return [order_line(o) for o in sorted(store.all(), key=lambda o: o.id)]
