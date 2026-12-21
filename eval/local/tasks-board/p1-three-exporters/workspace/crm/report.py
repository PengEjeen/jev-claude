from common import fmt


def contact_line(contact):
    return fmt.line([
        contact.id,
        fmt.text(contact.name),
        fmt.date(contact.joined),
        fmt.money(contact.balance_cents, contact.currency),
    ])


def contact_lines(store):
    return [contact_line(c) for c in sorted(store.all(), key=lambda c: c.id)]
