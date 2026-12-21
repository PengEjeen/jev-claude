from common import fmt


def export_csv(store):
    rows = sorted((i.as_dict() for i in store.all()), key=lambda r: r["id"])
    names = fmt.ordered(["id", "account", "issued", "due", "amount_cents", "currency", "memo"])
    out = [fmt.line(names)]
    for r in rows:
        cells = {
            "id": str(r["id"]),
            "account": fmt.text(r["account"]),
            "issued": fmt.date(r["issued"]),
            "due": fmt.date(r["due"]),
            "amount_cents": fmt.money(r["amount_cents"], r["currency"]),
            "currency": fmt.text(r["currency"]),
            "memo": fmt.text(r["memo"]),
        }
        out.append(fmt.line([cells[n] for n in names]))
    return "".join(l + "\n" for l in out)
