def group_by_currency(lines):
    """{currency: [lines priced in it]} with currencies in first-seen order."""
    groups = dict.fromkeys([l.unit_price.currency for l in lines], [])
    for line in lines:
        groups[line.unit_price.currency].append(line)
    return groups
