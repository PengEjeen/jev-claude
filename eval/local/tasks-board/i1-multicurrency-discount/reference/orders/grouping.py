def group_by_currency(lines):
    """{currency: [lines priced in it]} with currencies in first-seen order."""
    groups = {}
    for line in lines:
        groups.setdefault(line.unit_price.currency, []).append(line)
    return groups
