from common import fmt


def export_csv(store):
    rows = sorted((c.as_dict() for c in store.all()), key=lambda r: r["id"])
    names = fmt.ordered(["id", "name", "joined", "balance_cents", "currency", "comment"])
    out = [fmt.line(names)]
    for r in rows:
        cells = {
            "id": str(r["id"]),
            "name": fmt.text(r["name"]),
            "joined": fmt.date(r["joined"]),
            "balance_cents": fmt.money(r["balance_cents"], r["currency"]),
            "currency": fmt.text(r["currency"]),
            "comment": fmt.text(r["comment"]),
        }
        out.append(fmt.line([cells[n] for n in names]))
    return "".join(l + "\n" for l in out)
