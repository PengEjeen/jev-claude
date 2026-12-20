"""Deterministically generate task w2-warehouse-audit (stdlib only).

    python3 eval/local/tasks-large/generate_w2.py [TASK_DIR]

TASK_DIR defaults to w2-warehouse-audit next to this file. It writes task.json, workspace/, reference/ and
hidden/tests/audit_sites.py (hidden/tests/grade_audit.py is hand-written and left alone). The workspace is the w1
warehouse plus small stateful operations appended to existing domain modules (the sites to change and the
look-alike distractors); reference/ holds the full text of every module a correct solution edits, plus the new
audit module. One site table drives the starter code, the solved code and the hidden test data.
"""
import ast
import json
import pprint
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import generate

HERE = Path(__file__).resolve().parent
DEFAULT_OUT = HERE / "w2-warehouse-audit"

PROMPT = """Add an audit trail to the Warehouse toolkit (Python 3.9+, standard library only).

Create warehouse/core/audit.py with exactly this public API: LOG = [] (a module-level list, never rebound) and record(action, entity, entity_id, before, after), which appends {"action": action, "entity": entity, "entity_id": entity_id, "before": copy.deepcopy(before), "after": copy.deepcopy(after)} to LOG at call time and returns None.

Then bring every state-changing operation in the six domain packages (inventory, orders, billing, shipping, returns, reporting) under two rules. A state-changing operation is a public function or method (name without a leading underscore) that, on success, changes a stored money or stock record: a record that persists in a store, meaning a mapping of id -> record dict passed in, held by an object, or kept at module level (quantities, balances, amounts, the lines of an order, and so on). Read-only queries, previews and dry runs, formatting, logging into a journal, and functions that only work on a copy of state are not state-changing operations: leave them alone, they must not write audit entries.

Rule 1 (audit). Each call of a state-changing operation that actually changes the stored record calls audit.record exactly once, after the change, with: action = the name of that public function or method (not class-qualified, not a private helper's name); entity = the file name stem of the module that defines it (warehouse/inventory/zones.py -> "zones"); entity_id = the id the record is stored under; before and after = the whole stored record (what the store holds under that id) as it was before the first change and as it is after the last change (before is None when the call created the record, after is None when it removed it). One entry per call, even when the call changes several lines of one record. A call that fails (any exception, or a return value that reports failure or nothing done) or that leaves the stored record equal to what it was (dry run, no-op) records nothing.

Rule 2 (negative input). Any such operation that takes a numeric amount or quantity argument (money in cents, units, counts, or the numeric quantity of each line item it is given) raises ValueError for a negative value before it changes anything, and records nothing. Zero and all other existing behavior, return values and exceptions stay exactly as they are.

Add tests for your changes under tests/. Do not change any existing test."""

AUDIT_PY = '''"""Append-only audit trail for state-changing operations."""
import copy

LOG = []


def record(action, entity, entity_id, before, after):
    LOG.append({"action": action, "entity": entity, "entity_id": entity_id,
                "before": copy.deepcopy(before), "after": copy.deepcopy(after)})
'''

AUDIT_TEST = '''import unittest

from warehouse.core import audit
from warehouse.inventory.bins import pick_from_bin


class AuditTrail(unittest.TestCase):
    def setUp(self):
        audit.LOG.clear()

    def test_record_copies_state(self):
        state = {"n": 1}
        audit.record("a", "e", "id", state, state)
        state["n"] = 2
        self.assertEqual(audit.LOG[0]["after"], {"n": 1})

    def test_operation_audits_once_and_rejects_negative(self):
        store = {"B1": {"on_hand": 5, "status": "open"}}
        pick_from_bin(store, "B1", 2)
        self.assertEqual([(e["action"], e["entity"], e["after"]["on_hand"]) for e in audit.LOG],
                         [("pick_from_bin", "bins", 3)])
        with self.assertRaises(ValueError):
            pick_from_bin(store, "B1", -1)
        self.assertEqual(len(audit.LOG), 1)
'''

# ------------------------------------------------------------------ shape helpers


def ind(n):
    return "    " * n


def NEG(p, S, arg=None, n=1):
    a = arg or p["A"]
    if not S:
        return ""
    return '%sif %s < 0:\n%sraise ValueError("%s: negative %s")\n' % (ind(n), a, ind(n + 1), p["fn"], a)


def SNAP(S, n=1, src="rec"):
    return "%sbefore = copy.deepcopy(%s)\n" % (ind(n), src) if S else ""


def REC(p, S, n=1, after="rec", before="before"):
    if not S:
        return ""
    return '%saudit.record("%s", "%s", %s, %s, %s)\n' % (ind(n), p["fn"], p["mod"], p["ID"], before, after)


def doc(p):
    return '"""%s."""' % p["fn"].replace("_", " ").capitalize()


def base_spec(p, **kw):
    spec = dict(id="%s.%s.%s" % (p["pkg"], p["mod"], p["fn"]), pkg=p["pkg"], module="warehouse.%s.%s" % (p["pkg"], p["mod"]),
                action=p["fn"], entity=p["mod"], how="func", eid="R1", quiet=[], neg=None,
                records={"R1": {p["F"]: 50, "status": "open"}, "X2": {p["F"]: 50, "status": "held"}})
    spec.update(kw)
    return spec


def sub_check(p, n=1, bad='raise ValueError("%s: only %%d left" %% rec["%s"])'):
    return '%sif %s > rec["%s"]:\n%s%s\n' % (ind(n), p["A"], p["F"], ind(n + 1), bad % (p["fn"], p["F"]))


def op(p):
    return "-" if p["op"] == "sub" else "+"


# ------------------------------------------------------------------ site shapes: (params, solved) -> (code, [spec])


def sh_direct(p, S):
    fn, ID, F, A = p["fn"], p["ID"], p["F"], p["A"]
    sub = p["op"] == "sub"
    code = "def %s(store, %s, %s):\n    %s\n" % (fn, ID, A, doc(p)) + NEG(p, S) + "    rec = store[%s]\n" % ID
    code += sub_check(p) if sub else ""
    code += SNAP(S) + '    rec["%s"] %s= %s\n' % (F, op(p), A) + REC(p, S) + '    return rec["%s"]\n' % F
    errs = [(["Q9", 1], ("raises", "KeyError"))] + ([(["R1", 999], ("raises", "ValueError"))] if sub else [])
    return code, [base_spec(p, ok=["R1", 7], errs=errs, neg=["R1", -3])]


def sh_early(p, S):
    fn, ID, F, A = p["fn"], p["ID"], p["F"], p["A"]
    sub = p["op"] == "sub"
    code = "def %s(store, %s, %s):\n    %s\n" % (fn, ID, A, doc(p)) + NEG(p, S)
    code += '    rec = store.get(%s)\n    if rec is None or rec["status"] != "open":\n        return False\n' % ID
    if sub:
        code += '    if %s > rec["%s"]:\n        return False\n' % (A, F)
    code += SNAP(S) + '    rec["%s"] %s= %s\n' % (F, op(p), A) + REC(p, S) + "    return True\n"
    errs = [(["Q9", 1], ("returns", False)), (["X2", 1], ("returns", False))]
    errs += [(["R1", 999], ("returns", False))] if sub else []
    return code, [base_spec(p, ok=["R1", 7], errs=errs, neg=["R1", -3])]


def sh_try(p, S):
    fn, ID, F, A = p["fn"], p["ID"], p["F"], p["A"]
    code = "def %s(store, %s, %s):\n    %s\n" % (fn, ID, A, doc(p)) + NEG(p, S)
    code += '    try:\n        rec = store[%s]\n        new = rec["%s"] %s %s\n        if new < 0:\n' % (ID, F, op(p), A)
    code += '            raise ValueError("%s: would go negative")\n    except (KeyError, ValueError):\n        return None\n' % fn
    code += SNAP(S) + '    rec["%s"] = new\n' % F + REC(p, S) + "    return new\n"
    errs = [(["Q9", 1], ("returns", None))] + ([(["R1", 999], ("returns", None))] if p["op"] == "sub" else [])
    return code, [base_spec(p, ok=["R1", 7], errs=errs, neg=["R1", -3])]


def sh_lines(p, S):
    fn, ID, F = p["fn"], p["ID"], p["F"]
    sub = p["op"] == "sub"
    code = "def %s(store, %s, lines):\n    %s\n" % (fn, ID, doc(p))
    if S:
        code += '    for line in lines:\n        if line["qty"] < 0:\n            raise ValueError("%s: negative qty for %%s" %% line["sku"])\n' % fn
    code += '    rec = store[%s]\n    if rec["status"] != "open":\n        raise ValueError("%s: %%s is not open" %% %s)\n' % (ID, fn, ID)
    code += SNAP(S) + '    for line in lines:\n        have = rec["%s"][line["sku"]]\n' % F
    if sub:
        code += '        if line["qty"] > have:\n            raise ValueError("%s: short on %%s" %% line["sku"])\n' % fn
    code += '        rec["%s"][line["sku"]] = have %s line["qty"]\n' % (F, op(p)) + REC(p, S)
    code += '    return sum(rec["%s"].values())\n' % F
    recs = {"R1": {F: {"S1": 20, "S2": 8}, "status": "open"}, "X2": {F: {"S1": 20}, "status": "held"}}
    one = {"sku": "S1", "qty": 3}
    errs = [(["Q9", [one]], ("raises", "KeyError")), (["X2", [one]], ("raises", "ValueError")),
            (["R1", [one, {"sku": "ZZ", "qty": 1}]], ("raises", "KeyError"))]
    errs += [(["R1", [{"sku": "S2", "qty": 99}]], ("raises", "ValueError"))] if sub else []
    return code, [base_spec(p, records=recs, ok=["R1", [one, {"sku": "S2", "qty": 2}]], errs=errs,
                            neg=["R1", [{"sku": "S1", "qty": 1}, {"sku": "S2", "qty": -4}]])]


def sh_dry(p, S):
    fn, ID, F, A = p["fn"], p["ID"], p["F"], p["A"]
    code = "def %s(store, %s, %s, dry_run=False):\n    %s\n" % (fn, ID, A, doc(p)) + NEG(p, S)
    code += '    rec = store[%s]\n    new = rec["%s"] %s %s\n    if new < 0:\n        raise ValueError("%s: would go negative")\n' % (ID, F, op(p), A, fn)
    code += "    if dry_run:\n        return new\n" + SNAP(S) + '    rec["%s"] = new\n' % F + REC(p, S) + "    return new\n"
    errs = [(["Q9", 1], ("raises", "KeyError"))] + ([(["R1", 999], ("raises", "ValueError"))] if p["op"] == "sub" else [])
    return code, [base_spec(p, ok=["R1", 7], errs=errs, quiet=[["R1", 7, True]], neg=["R1", -3])]


def sh_noop(p, S):
    fn, ID, F, A = p["fn"], p["ID"], p["F"], p["A"]
    code = "def %s(store, %s, %s):\n    %s\n" % (fn, ID, A, doc(p)) + NEG(p, S) + "    rec = store[%s]\n" % ID
    code += '    if rec["%s"] == %s:\n        return rec["%s"]\n' % (F, A, F) + SNAP(S) + '    rec["%s"] = %s\n' % (F, A) + REC(p, S)
    code += "    return %s\n" % A
    return code, [base_spec(p, ok=["R1", 70], errs=[(["Q9", 1], ("raises", "KeyError"))], quiet=[["R1", 50]], neg=["R1", -3])]


def sh_create(p, S):
    fn, ID, F, A = p["fn"], p["ID"], p["F"], p["A"]
    code = "def %s(store, %s, %s):\n    %s\n" % (fn, ID, A, doc(p)) + NEG(p, S)
    code += '    if %s in store:\n        raise ValueError("%s: %%s already exists" %% %s)\n' % (ID, fn, ID)
    code += '    store[%s] = {"%s": %s, "status": "open"}\n' % (ID, F, A) + REC(p, S, after="store[%s]" % ID, before="None")
    code += "    return store[%s]\n" % ID
    return code, [base_spec(p, eid="N1", ok=["N1", 12], errs=[(["R1", 5], ("raises", "ValueError"))], neg=["N1", -3])]


def sh_remove(p, S):
    fn, ID, F = p["fn"], p["ID"], p["F"]
    code = "def %s(store, %s):\n    %s\n" % (fn, ID, doc(p))
    if p.get("pop"):
        code += '    if %s not in store or store[%s]["%s"]:\n        return False\n    rec = store.pop(%s)\n' % (ID, ID, F, ID)
        code += SNAP(S) + REC(p, S, after="None")
    else:
        code += '    rec = store.get(%s)\n    if rec is None:\n        return False\n    if rec["%s"] != 0:\n        return False\n' % (ID, F)
        code += SNAP(S) + "    del store[%s]\n" % ID + REC(p, S, after="None")
    code += "    return True\n"
    recs = {"R1": {F: 50, "status": "open"}, "E1": {F: 0, "status": "open"}}
    return code, [base_spec(p, records=recs, eid="E1", ok=["E1"], errs=[(["Q9"], ("returns", False)), (["R1"], ("returns", False))])]


def sh_method(p, S):
    fn, ID, F, A, cls = p["fn"], p["ID"], p["F"], p["A"], p["cls"]
    sub = p["op"] == "sub"
    head = 'class %s(object):\n    """Keeps %s records by id."""\n\n    def __init__(self, records=None):\n        self.records = {} if records is None else records\n\n' % (cls, F)
    if p.get("helper"):
        code = head + "    def %s(self, %s, %s):\n        %s\n" % (fn, ID, A, doc(p)) + NEG(p, S, n=2)
        code += '        rec = self.records.get(%s)\n        if rec is None:\n            return None\n' % ID
        code += SNAP(S, 2) + "        self._shift(rec, %s)\n" % A + REC(p, S, 2) + '        return rec["%s"]\n\n' % F
        code += '    def _shift(self, rec, n):\n        rec["%s"] %s= n\n' % (F, op(p))
        errs = [(["Q9", 1], ("returns", None))]
    else:
        code = head + "    def %s(self, %s, %s):\n        %s\n" % (fn, ID, A, doc(p)) + NEG(p, S, n=2) + "        rec = self.records[%s]\n" % ID
        code += sub_check(p, 2) if sub else ""
        code += SNAP(S, 2) + '        rec["%s"] %s= %s\n' % (F, op(p), A) + REC(p, S, 2) + '        return rec["%s"]\n' % F
        errs = [(["Q9", 1], ("raises", "KeyError"))] + ([(["R1", 999], ("raises", "ValueError"))] if sub else [])
    return code, [base_spec(p, how="method", cls=cls, ok=["R1", 7], errs=errs, neg=["R1", -3])]


def sh_helper2(p, S):
    fn, fn2, ID, F, A = p["fn"], p["fn2"], p["ID"], p["F"], p["A"]
    code = 'def _shift_%s(rec, delta):\n    rec["%s"] += delta\n\n\n' % (fn, F)
    code += "def %s(store, %s, %s):\n    %s\n" % (fn, ID, A, doc(p)) + NEG(p, S) + "    rec = store[%s]\n" % ID
    code += SNAP(S) + "    _shift_%s(rec, %s)\n" % (fn, A) + REC(p, S) + '    return rec["%s"]\n\n\n' % F
    q = dict(p, fn=fn2)
    code += "def %s(store, %s, %s):\n    %s\n" % (fn2, ID, A, doc(q)) + NEG(q, S) + "    rec = store[%s]\n" % ID
    code += sub_check(q) + SNAP(S) + "    _shift_%s(rec, -%s)\n" % (fn, A) + REC(q, S) + '    return rec["%s"]\n' % F
    s1 = base_spec(p, ok=["R1", 7], errs=[(["Q9", 1], ("raises", "KeyError"))], neg=["R1", -3])
    s2 = base_spec(q, ok=["R1", 7], errs=[(["Q9", 1], ("raises", "KeyError")), (["R1", 999], ("raises", "ValueError"))], neg=["R1", -3])
    return code, [s1, s2]


def sh_global(p, S):
    fn, ID, F, A = p["fn"], p["ID"], p["F"], p["A"]
    sub = p["op"] == "sub"
    g = "_" + fn.upper()
    code = "%s = {}\n\n\ndef %s(%s, %s):\n    %s\n" % (g, fn, ID, A, doc(p)) + NEG(p, S) + "    rec = %s[%s]\n" % (g, ID)
    code += sub_check(p) if sub else ""
    code += SNAP(S) + '    rec["%s"] %s= %s\n' % (F, op(p), A) + REC(p, S) + '    return rec["%s"]\n' % F
    errs = [(["Q9", 1], ("raises", "KeyError"))] + ([(["R1", 999], ("raises", "ValueError"))] if sub else [])
    return code, [base_spec(p, how="global", gname=g, ok=["R1", 7], errs=errs, neg=["R1", -3])]


def sh_dispatch(p, S):
    fn, ID, F, A = p["fn"], p["ID"], p["F"], p["A"]
    h = "_%s_" % fn
    code = 'def %srecv(rec, n):\n    rec["%s"] += n\n\n\n' % (h, F)
    code += 'def %stake(rec, n):\n    if n > rec["%s"]:\n        raise ValueError("%s: only %%d left" %% rec["%s"])\n    rec["%s"] -= n\n\n\n' % (h, F, fn, F, F)
    code += '%sHANDLERS = {"recv": %srecv, "take": %stake}\n\n\n' % (h.upper(), h, h)
    code += "def %s(store, %s, kind, %s):\n    %s\n" % (fn, ID, A, doc(p)) + NEG(p, S)
    code += "    handler = %sHANDLERS[kind]\n    rec = store[%s]\n" % (h.upper(), ID) + SNAP(S)
    code += "    handler(rec, %s)\n" % A + REC(p, S) + '    return rec["%s"]\n' % F
    errs = [(["Q9", "recv", 1], ("raises", "KeyError")), (["R1", "zzz", 1], ("raises", "KeyError")), (["R1", "take", 999], ("raises", "ValueError"))]
    return code, [base_spec(p, ok=["R1", "take", 5], errs=errs, neg=["R1", "recv", -3])]


def sh_update(p, S):
    fn, ID, F, A = p["fn"], p["ID"], p["F"], p["A"]
    code = "def %s(store, %s, %s):\n    %s\n" % (fn, ID, A, doc(p)) + NEG(p, S) + "    rec = store[%s]\n" % ID
    code += '    if rec["status"] != "open":\n        raise ValueError("%s: %%s is closed" %% %s)\n' % (fn, ID)
    code += '    remaining = rec["%s"] - %s\n    if remaining < 0:\n        raise ValueError("%s: only %%d left" %% rec["%s"])\n' % (F, A, fn, F)
    code += SNAP(S) + '    rec.update({"%s": remaining, "status": "settled" if remaining == 0 else "open"})\n' % F + REC(p, S)
    code += '    return rec["status"]\n'
    errs = [(["Q9", 1], ("raises", "KeyError")), (["X2", 1], ("raises", "ValueError")), (["R1", 999], ("raises", "ValueError"))]
    return code, [base_spec(p, ok=["R1", 50], errs=errs, neg=["R1", -3])]


def sh_prune(p, S):
    fn, ID, F = p["fn"], p["ID"], p["F"]
    code = "def %s(store, %s):\n    %s\n    rec = store[%s]\n" % (fn, ID, doc(p), ID) + SNAP(S)
    code += '    kept = [row for row in rec["rows"] if row["%s"] > 0]\n    removed = len(rec["rows"]) - len(kept)\n    rec["rows"] = kept\n' % F
    code += ("    if removed:\n" + REC(p, S, 2) if S else "") + "    return removed\n"
    recs = {"R1": {"rows": [{F: 3}, {F: 0}, {F: 5}], "status": "open"}, "C3": {"rows": [{F: 3}, {F: 5}], "status": "open"}}
    return code, [base_spec(p, records=recs, ok=["R1"], errs=[(["Q9"], ("raises", "KeyError"))], quiet=[["C3"]])]


def sh_nested(p, S):
    fn, ID, A = p["fn"], p["ID"], p["A"]
    code = "def %s(store, %s, slot, %s):\n    %s\n" % (fn, ID, A, doc(p)) + NEG(p, S) + "    rec = store[%s]\n" % ID
    code += '    if rec["status"] != "open":\n        raise ValueError("%s: %%s is closed" %% %s)\n' % (fn, ID) + SNAP(S)
    code += '    slots = rec["slots"]\n    slots[slot] = slots.get(slot, 0) + %s\n    rec["total"] = sum(slots.values())\n' % A
    code += REC(p, S) + '    return rec["total"]\n'
    recs = {"R1": {"slots": {"a": 5, "b": 3}, "total": 8, "status": "open"}, "X2": {"slots": {}, "total": 0, "status": "held"}}
    errs = [(["Q9", "a", 1], ("raises", "KeyError")), (["X2", "a", 1], ("raises", "ValueError"))]
    return code, [base_spec(p, records=recs, ok=["R1", "a", 4], errs=errs, neg=["R1", "a", -2])]


def sh_fifo(p, S):
    fn, ID, A = p["fn"], p["ID"], p["A"]
    code = "def %s(store, %s, %s):\n    %s\n" % (fn, ID, A, doc(p)) + NEG(p, S) + "    rec = store[%s]\n" % ID + SNAP(S)
    code += '    need = %s\n    for batch in rec["batches"]:\n        take = min(batch["qty"], need)\n        batch["qty"] -= take\n' % A
    code += '        need -= take\n        if need == 0:\n            break\n    if need:\n        raise ValueError("%s: short by %%d" %% need)\n' % fn
    code += REC(p, S) + "    return %s\n" % A
    recs = {"R1": {"batches": [{"qty": 10}, {"qty": 20}], "status": "open"}}
    errs = [(["Q9", 1], ("raises", "KeyError")), (["R1", 999], ("raises", "ValueError"))]
    return code, [base_spec(p, records=recs, ok=["R1", 14], errs=errs, neg=["R1", -3])]


SHAPES = {k[3:]: v for k, v in globals().items() if k.startswith("sh_")}


def site(pkg, mod, shape, fn, ID, F, A="qty", op="add", **kw):
    return dict(pkg=pkg, mod=mod, shape=shape, fn=fn, ID=ID, F=F, A=A, op=op, **kw)


SITES = [
    # inventory
    site("inventory", "bins", "direct", "pick_from_bin", "bin_id", "on_hand", op="sub"),
    site("inventory", "lots", "fifo", "consume_lots", "lot_group", "batches"),
    site("inventory", "adjustments", "update", "settle_adjustment", "adj_id", "pending_units", "units"),
    site("inventory", "transfers", "early", "receive_transfer", "transfer_id", "received"),
    site("inventory", "holds", "lines", "release_hold_lines", "hold_id", "held", op="sub"),
    site("inventory", "cycle_counts", "noop", "set_counted_qty", "count_id", "counted", "counted"),
    site("inventory", "receiving", "helper2", "receive_pallet", "dock_id", "received", "units", fn2="reject_pallet"),
    site("inventory", "pallets", "method", "load_pallet", "pallet_id", "loaded", cls="PalletBook"),
    # orders
    site("orders", "carts", "direct", "add_to_cart", "cart_id", "items"),
    site("orders", "coupons", "early", "redeem_coupon", "coupon_id", "uses_left", "uses", op="sub"),
    site("orders", "allocations", "lines", "allocate_lines", "order_id", "available", op="sub"),
    site("orders", "backorders", "try", "queue_backorder", "bo_id", "waiting"),
    site("orders", "amendments", "dry", "amend_quantity", "order_id", "open_qty", op="sub"),
    site("orders", "cancellations", "remove", "cancel_empty_order", "order_id", "open_qty"),
    site("orders", "substitutions", "dispatch", "apply_substitution", "order_id", "reserved"),
    site("orders", "gift_wrap", "method", "charge_wrap", "order_id", "wrap_cents", "fee_cents", cls="GiftWrapDesk"),
    site("orders", "quotes", "create", "open_quote", "quote_id", "total_cents", "total_cents"),
    # billing
    site("billing", "payments", "direct", "apply_payment", "acct_id", "owed_cents", "amount_cents", op="sub"),
    site("billing", "credit_notes", "global", "issue_credit_note", "note_id", "credit_cents", "amount_cents"),
    site("billing", "writeoffs", "update", "write_off_balance", "inv_id", "owed_cents", "amount_cents"),
    site("billing", "fees", "noop", "set_late_fee", "acct_id", "fee_cents", "fee_cents"),
    site("billing", "prepayments", "early", "top_up_prepayment", "acct_id", "prepaid_cents", "amount_cents"),
    site("billing", "ledgers", "nested", "post_ledger_entry", "ledger_id", "total", "amount_cents"),
    site("billing", "disputes", "try", "hold_disputed_amount", "inv_id", "disputed_cents", "amount_cents"),
    site("billing", "reconciliation", "prune", "drop_empty_rows", "rec_id", "cents"),
    site("billing", "schedules", "method", "collect_installment", "plan_id", "collected_cents", "amount_cents", cls="InstallmentPlan", helper=True),
    # shipping
    site("shipping", "labels", "direct", "add_label_cost", "parcel_id", "label_cents", "cost_cents"),
    site("shipping", "insurance", "early", "raise_insured_value", "parcel_id", "insured_cents", "value_cents"),
    site("shipping", "claims", "update", "settle_claim", "claim_id", "claim_cents", "amount_cents"),
    site("shipping", "manifests", "lines", "load_manifest_lines", "manifest_id", "free", op="sub"),
    site("shipping", "packaging", "fifo", "draw_packaging", "pool_id", "batches"),
    site("shipping", "pickups", "dry", "schedule_pickup_load", "pickup_id", "parcels"),
    site("shipping", "dispatch", "dispatch", "route_adjustment", "route_id", "load_units"),
    site("shipping", "tracking", "noop", "set_declared_value", "track_id", "declared_cents", "cents"),
    site("shipping", "customs", "create", "open_customs_entry", "entry_id", "duty_cents", "duty_cents"),
    # returns
    site("returns", "restock_bins", "direct", "restock_returned_units", "bin_id", "on_hand"),
    site("returns", "scrap", "early", "scrap_units", "scrap_id", "scrapped"),
    site("returns", "credits", "remove", "expire_credit", "credit_id", "credit_cents", pop=True),
    site("returns", "refurb", "nested", "record_refurb_units", "job_id", "total"),
    site("returns", "inspections", "lines", "accept_inspection_lines", "rma_id", "accepted"),
    site("returns", "dispositions", "dispatch", "apply_disposition", "rma_id", "disposed"),
    site("returns", "exchanges", "method", "swap_units", "rma_id", "swapped", cls="ExchangeDesk", helper=True),
    site("returns", "vendor_claims", "noop", "set_claim_cents", "claim_id", "claim_cents", "cents"),
    site("returns", "warranties", "update", "consume_warranty_cents", "warranty_id", "remaining_cents", "amount_cents"),
    # reporting
    site("reporting", "snapshots", "direct", "bump_snapshot_total", "snap_id", "total_cents", "amount_cents"),
    site("reporting", "caches", "noop", "set_cached_total", "key", "cents", "cents"),
    site("reporting", "thresholds", "early", "raise_threshold", "th_id", "limit_cents", "cents"),
    site("reporting", "forecasts", "dry", "adjust_forecast_units", "fc_id", "units", "units"),
    site("reporting", "rollups", "lines", "merge_rollup_lines", "rollup_id", "totals"),
    site("reporting", "scorecards", "try", "credit_scorecard", "sc_id", "units_sold", "units"),
    site("reporting", "kpis", "update", "close_kpi_budget", "kpi_id", "budget_cents", "cents"),
    site("reporting", "exports", "prune", "purge_empty_export_rows", "export_id", "rows_cents"),
    site("reporting", "anomalies", "create", "open_anomaly_hold", "anomaly_id", "held_cents", "cents"),
]

# ------------------------------------------------------------------ distractors: look similar, must not audit

D_REC = {"on_hand": 50, "status": "open", "reserved": 5, "rows": [{"on_hand": 3}, {"on_hand": 9}]}


def dist(pkg, mod, kind, fn, label="stock"):
    return dict(pkg=pkg, mod=mod, kind=kind, fn=fn, label=label)


DISTRACTORS = [
    dist("inventory", "bins", "getter", "bin_available"),
    dist("inventory", "lots", "preview", "preview_lot_pick"),
    dist("inventory", "labels", "format", "format_bin_label"),
    dist("inventory", "zones", "log", "log_zone_move"),
    dist("orders", "carts", "preview", "cart_after_removal"),
    dist("orders", "coupons", "format", "describe_coupon"),
    dist("orders", "notes", "log", "log_order_note"),
    dist("orders", "splits", "snapshot", "snapshot_split_state"),
    dist("billing", "statements", "format", "render_statement_line"),
    dist("billing", "aging", "check", "can_cover_balance"),
    dist("billing", "receipts", "log", "log_receipt_text"),
    dist("billing", "accounts", "total", "sum_open_accounts"),
    dist("shipping", "scans", "format", "format_scan_row"),
    dist("shipping", "routes", "getter", "route_free_units"),
    dist("shipping", "zones", "localpop", "route_worklist"),
    dist("shipping", "delivery_windows", "log", "log_window_change"),
    dist("returns", "grading", "format", "format_grade_line"),
    dist("returns", "windows", "check", "can_accept_units"),
    dist("returns", "photos", "log", "log_photo_note"),
    dist("returns", "queues", "preview", "preview_queue_move"),
    dist("reporting", "csv_writer", "format", "format_csv_cell"),
    dist("reporting", "dashboards", "total", "dashboard_total_units"),
    dist("reporting", "templates", "log", "log_report_run"),
    dist("reporting", "trends", "preview", "trend_after_shift"),
]


def distractor(d, S=False):
    fn, F = d["fn"], "on_hand"
    k = d["kind"]
    if k == "getter":
        code = 'def %s(store, key):\n    """Units free to promise: on hand minus reserved."""\n    rec = store[key]\n    return rec["%s"] - rec.get("reserved", 0)\n' % (fn, F)
        call = "m.%s(store, 'R1')" % fn
    elif k == "preview":
        code = 'def %s(store, key, qty):\n    """What the record would look like after taking qty; the store is not touched."""\n    rec = dict(store[key])\n    rec["%s"] -= qty\n    rec["status"] = "empty" if rec["%s"] <= 0 else rec["status"]\n    return rec\n' % (fn, F, F)
        call = "m.%s(store, 'R1', 7)" % fn
    elif k == "format":
        code = 'def %s(rec):\n    """One display line for a record."""\n    return "%%-8s %%6d %%s" %% (rec["status"], rec["%s"], "*" if rec.get("reserved") else "-")\n' % (fn, F)
        call = "m.%s(store['R1'])" % fn
    elif k == "log":
        code = 'def %s(journal, key, text):\n    """Append a free-text line to the journal list (not a stock or money record)."""\n    journal.append("%%s: %%s" %% (key, text))\n    return len(journal)\n' % fn
        call = "m.%s(journal, 'R1', 'checked')" % fn
    elif k == "snapshot":
        code = 'def %s(store):\n    """Independent copy of every record, for reports."""\n    return {key: dict(rec) for key, rec in store.items()}\n' % fn
        call = "m.%s(store)" % fn
    elif k == "check":
        code = 'def %s(store, key, qty):\n    """True when the record holds at least qty (nothing is changed)."""\n    rec = store.get(key)\n    return rec is not None and rec["status"] == "open" and qty <= rec["%s"]\n' % (fn, F)
        call = "m.%s(store, 'R1', 7)" % fn
    elif k == "total":
        code = 'def %s(store):\n    """Sum of the on-hand figures over all records."""\n    return sum(rec["%s"] for rec in store.values())\n' % (fn, F)
        call = "m.%s(store)" % fn
    else:  # localpop
        code = 'def %s(store, key):\n    """Rows largest first as a worklist; the stored rows stay as they are."""\n    work = sorted(store[key]["rows"], key=lambda row: -row["%s"])\n    out = []\n    while work:\n        out.append(work.pop(0))\n    return out\n' % (fn, F)
        call = "m.%s(store, 'R1')" % fn
    spec = dict(id="%s.%s.%s" % (d["pkg"], d["mod"], fn), pkg=d["pkg"], module="warehouse.%s.%s" % (d["pkg"], d["mod"]),
                records={"R1": D_REC, "X2": dict(D_REC, status="held")}, call=call)
    return code, spec


# ------------------------------------------------------------------ assembly

# Runs inside a copy of workspace + reference: what the reference returns for the ok and zero calls, and whether it audits them.
PROBE = '''
import copy, functools, json, sys
from importlib import import_module

def build(spec):
    import_module("warehouse.core.audit").LOG.clear()
    module = import_module(spec["module"])
    store = copy.deepcopy(spec["records"])
    if spec["how"] == "global":
        shared = getattr(module, spec["gname"]); shared.clear(); shared.update(store)
        return getattr(module, spec["action"]), shared
    if spec["how"] == "method":
        return getattr(getattr(module, spec["cls"])(store), spec["action"]), store
    return functools.partial(getattr(module, spec["action"]), store), store

def call(spec, args):
    fn, store = build(spec)
    try:
        out = ["returns", repr(fn(*copy.deepcopy(args)))]
    except Exception as exc:
        out = ["raises", type(exc).__name__]
    return out + [len(import_module("warehouse.core.audit").LOG)]

specs = json.load(sys.stdin)
res = []
for spec in specs:
    ok = call(spec, spec["ok"])
    zero = call(spec, spec["zero"]) if spec["zero"] is not None else None
    res.append([ok, zero])
print(json.dumps(res))
'''


def zeroed(x):
    """The same call arguments with every negative number replaced by zero."""
    if isinstance(x, list):
        return [zeroed(i) for i in x]
    if isinstance(x, dict):
        return {k: zeroed(v) for k, v in x.items()}
    return 0 if isinstance(x, int) and x < 0 else x


def probe(out, specs):
    """Fill ok_ret, zero, zero_out and zero_audits from the reference solution's own behavior."""
    for s in specs:
        s["zero"] = None if s["neg"] is None else zeroed(s["neg"])
    with tempfile.TemporaryDirectory() as work:
        for part in ("workspace", "reference"):
            shutil.copytree(out / part, work, dirs_exist_ok=True)
        done = subprocess.run([sys.executable, "-B", "-c", PROBE], cwd=work, input=json.dumps(specs), check=True,
                              capture_output=True, text=True, env={"PYTHONDONTWRITEBYTECODE": "1", "PATH": "/usr/bin:/bin"})
    for s, (ok, zero) in zip(specs, json.loads(done.stdout)):
        assert ok[0] == "returns" and ok[2] == 1, (s["id"], ok)
        s["ok_ret"] = ast.literal_eval(ok[1])
        if zero:
            s["zero_out"] = ("raises", zero[1]) if zero[0] == "raises" else ("returns", ast.literal_eval(zero[1]))
            s["zero_audits"] = zero[2]
            assert zero[2] in (0, 1) and zero[1] != "ValueError", (s["id"], zero)


def write(root, rel, text):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def generate_task(out):
    out = Path(out)
    for sub in ("workspace", "reference"):
        if (out / sub).exists():
            shutil.rmtree(out / sub)
    generate.generate(out / "workspace")
    parts = {}  # relative path -> [(starter code, solved code)]
    specs, dspecs = [], []
    for s in SITES:
        starter, sp = SHAPES[s["shape"]](s, False)
        solved, _ = SHAPES[s["shape"]](s, True)
        parts.setdefault("warehouse/%s/%s.py" % (s["pkg"], s["mod"]), []).append((starter, solved))
        specs += sp
    for d in DISTRACTORS:
        code, sp = distractor(d)
        parts.setdefault("warehouse/%s/%s.py" % (d["pkg"], d["mod"]), []).append((code, code))
        dspecs.append(sp)
    site_files = {"warehouse/%s/%s.py" % (s["pkg"], s["mod"]) for s in SITES}
    for rel, blocks in sorted(parts.items()):
        base = (out / "workspace" / rel).read_text(encoding="utf-8")
        write(out / "workspace", rel, base + "\n\n" + "\n\n".join(b[0] for b in blocks))
        if rel not in site_files:
            continue  # distractor-only module: a correct solution leaves it alone
        fixed = base.replace("import datetime\n", "import copy\nimport datetime\n", 1).replace(
            "import re\n", "import re\n\nfrom warehouse.core import audit\n", 1)
        write(out / "reference", rel, fixed + "\n\n" + "\n\n".join(b[1] for b in blocks))
    write(out / "reference", "warehouse/core/audit.py", AUDIT_PY)
    write(out / "reference", "tests/test_audit.py", AUDIT_TEST)
    probe(out, specs)
    header = '"""Generated by generate_w2.py: behavior specs of the qualifying sites and of the distractors."""\n\n'
    write(out, "hidden/tests/audit_sites.py", header + "SITES = %s\n\nDISTRACTORS = %s\n" % (
        pprint.pformat(specs, width=118), pprint.pformat(dspecs, width=118)))
    task = {"prompt": PROMPT, "test_cmd": ["python3", "-m", "tests.grade_audit"], "test_timeout_s": 120}
    write(out, "task.json", json.dumps(task, indent=2) + "\n")


if __name__ == "__main__":
    generate_task(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT)
