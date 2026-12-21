from common import fmt


def export_csv(store):
    rows = sorted((o.as_dict() for o in store.all()), key=lambda r: r["id"])
    names = fmt.ordered(["id", "customer", "placed_on", "total_cents", "currency", "note"])
    out = [fmt.line(names)]
    for r in rows:
        cells = {
            "id": str(r["id"]),
            "customer": fmt.text(r["customer"]),
            "placed_on": fmt.date(r["placed_on"]),
            "total_cents": fmt.money(r["total_cents"], r["currency"]),
            "currency": fmt.text(r["currency"]),
            "note": fmt.text(r["note"]),
        }
        out.append(fmt.line([cells[n] for n in names]))
    return "".join(l + "\n" for l in out)
