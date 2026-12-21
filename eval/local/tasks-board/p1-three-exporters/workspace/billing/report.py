from common import fmt


def invoice_line(invoice):
    return fmt.line([
        str(invoice.id),
        fmt.text(invoice.account),
        fmt.date(invoice.due),
        fmt.money(invoice.amount_cents, invoice.currency),
    ])


def invoice_lines(store):
    return [invoice_line(i) for i in sorted(store.all(), key=lambda i: i.id)]
