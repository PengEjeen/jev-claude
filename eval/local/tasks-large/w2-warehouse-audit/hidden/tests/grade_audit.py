"""Audit-trail acceptance tests. Imports happen inside tests so a missing module fails one test, not the run.

Site data (what to call and what to expect) comes from tests/audit_sites.py. Per package there is one test per
qualifying site and one per distractor; three cross-package scenarios (Integration) give JEV_INTEGRATION_TESTS.
"""
import builtins
import copy
import functools
from importlib import import_module
import unittest

from tests.audit_sites import DISTRACTORS, SITES

PACKAGES = ("inventory", "orders", "billing", "shipping", "returns", "reporting")


def audit():
    return import_module("warehouse.core.audit")


def build(spec, clear=True):
    """Fresh store and the callable under test, with the audit log cleared unless clear is False."""
    if clear:
        audit().LOG.clear()
    module = import_module(spec["module"])
    store = copy.deepcopy(spec["records"])
    if spec["how"] == "global":
        shared = getattr(module, spec["gname"])
        shared.clear()
        shared.update(store)
        return getattr(module, spec["action"]), shared
    if spec["how"] == "method":
        return getattr(getattr(module, spec["cls"])(store), spec["action"]), store
    return functools.partial(getattr(module, spec["action"]), store), store


def expected_entry(spec, before, store):
    return {"action": spec["action"], "entity": spec["entity"], "entity_id": spec["eid"],
            "before": before, "after": copy.deepcopy(store.get(spec["eid"]))}


def check_ok(tc, spec):
    fn, store = build(spec)
    before = copy.deepcopy(store.get(spec["eid"]))
    tc.assertEqual(fn(*copy.deepcopy(spec["ok"])), spec["ok_ret"])
    tc.assertEqual(audit().LOG, [expected_entry(spec, before, store)])


def check_attempt(tc, fn, args, outcome):
    kind, value = outcome
    if kind == "raises":
        with tc.assertRaises(getattr(builtins, value)):
            fn(*copy.deepcopy(args))
    else:
        tc.assertEqual(fn(*copy.deepcopy(args)), value)


def check_errors(tc, spec):
    for args, outcome in spec["errs"]:
        fn, _ = build(spec)
        check_attempt(tc, fn, args, outcome)
        tc.assertEqual(audit().LOG, [], "audit entry on failed call %r" % (args,))


def check_quiet(tc, spec):
    for args in spec["quiet"]:
        fn, store = build(spec)
        before = copy.deepcopy(store)
        fn(*copy.deepcopy(args))
        tc.assertEqual(store, before)
        tc.assertEqual(audit().LOG, [], "audit entry on no-op call %r" % (args,))


def check_negative(tc, spec):
    if spec["neg"] is None:
        return
    fn, store = build(spec)
    before = copy.deepcopy(store)
    with tc.assertRaises(ValueError):
        fn(*copy.deepcopy(spec["neg"]))
    tc.assertEqual(store, before, "state changed before the negative value was rejected")
    tc.assertEqual(audit().LOG, [])


def check_zero(tc, spec):
    """Zero is not negative: it behaves and audits exactly as the reference does."""
    if spec["zero"] is None:
        return
    fn, store = build(spec)
    before = copy.deepcopy(store.get(spec["eid"]))
    check_attempt(tc, fn, spec["zero"], spec["zero_out"])
    entry = expected_entry(spec, before, store)
    if entry["before"] == entry["after"]:
        # Rule 1 audits only calls that actually change the record: an unchanged record may be audited or not.
        tc.assertIn(audit().LOG, ([], [entry]))
    else:
        tc.assertEqual(audit().LOG, [entry] * spec["zero_audits"])


def check_distractor(tc, spec):
    audit().LOG.clear()
    module = import_module(spec["module"])
    store, journal = copy.deepcopy(spec["records"]), []
    eval(spec["call"], {"m": module, "store": store, "journal": journal})
    tc.assertEqual(audit().LOG, [], "audit entry from a read-only function")
    tc.assertEqual(store, spec["records"], "a read-only function changed the store")


def site_test(spec):
    def test(self):
        check_ok(self, spec)
        check_errors(self, spec)
        check_quiet(self, spec)
        check_negative(self, spec)
        check_zero(self, spec)
    return test


def distractor_test(spec):
    return lambda self: check_distractor(self, spec)


for _pkg in PACKAGES:
    _tests = {"test_site_" + s["id"].replace(".", "_"): site_test(s) for s in SITES if s["pkg"] == _pkg}
    _tests.update({"test_distractor_" + d["id"].replace(".", "_"): distractor_test(d) for d in DISTRACTORS if d["pkg"] == _pkg})
    globals()[_pkg.title()] = type(_pkg.title(), (unittest.TestCase,), _tests)


class RecordContract(unittest.TestCase):
    def test_record_returns_none_and_logs_independent_copies(self):
        log = audit().LOG
        log.clear()
        before, after = {"n": [1]}, {"n": [2]}
        self.assertIsNone(audit().record("a", "e", "id", before, after))
        before["n"].append(9)
        after["n"].append(9)
        self.assertEqual(log, [{"action": "a", "entity": "e", "entity_id": "id", "before": {"n": [1]}, "after": {"n": [2]}}])
        self.assertIs(audit().LOG, log)


class Integration(unittest.TestCase):
    PICKS = ("inventory.bins.pick_from_bin", "orders.allocations.allocate_lines", "shipping.labels.add_label_cost",
             "billing.payments.apply_payment", "returns.restock_bins.restock_returned_units",
             "reporting.snapshots.bump_snapshot_total")

    def run_distractors(self, pkg=None):
        for d in DISTRACTORS:
            if pkg in (None, d["pkg"]):
                eval(d["call"], {"m": import_module(d["module"]), "store": copy.deepcopy(d["records"]), "journal": []})

    def test_fulfilment_trail_skips_failures_and_reads(self):
        by_id = {s["id"]: s for s in SITES}
        audit().LOG.clear()
        expected = []
        for sid in self.PICKS:
            spec = by_id[sid]
            fn, store = build(spec, clear=False)
            check_attempt(self, fn, *spec["errs"][0])
            self.run_distractors(spec["pkg"])
            before = copy.deepcopy(store.get(spec["eid"]))
            fn(*copy.deepcopy(spec["ok"]))
            expected.append(expected_entry(spec, before, store))
        self.assertEqual(audit().LOG, expected)

    def test_every_site_audits_once_in_one_session(self):
        audit().LOG.clear()
        expected = []
        for spec in SITES:
            fn, store = build(spec, clear=False)
            before = copy.deepcopy(store.get(spec["eid"]))
            fn(*copy.deepcopy(spec["ok"]))
            expected.append(expected_entry(spec, before, store))
            self.assertEqual(audit().LOG, expected, spec["id"])
        self.run_distractors()
        self.assertEqual(len(audit().LOG), len(SITES))

    def test_every_guard_holds_across_packages(self):
        for spec in SITES:
            with self.subTest(site=spec["id"]):
                check_errors(self, spec)
                check_quiet(self, spec)
                check_negative(self, spec)
                check_zero(self, spec)
        for spec in DISTRACTORS:
            with self.subTest(distractor=spec["id"]):
                check_distractor(self, spec)


class GradeResult(unittest.TextTestResult):
    def __init__(self, *args):
        super().__init__(*args)
        self.integration_total = self.integration_passed = 0
        self.per_package = {pkg: [0, 0] for pkg in PACKAGES}

    def startTest(self, test):
        super().startTest(test)
        self.integration_total += isinstance(test, Integration)
        if type(test).__name__.lower() in self.per_package:
            self.per_package[type(test).__name__.lower()][1] += 1

    def addSuccess(self, test):
        super().addSuccess(test)
        self.integration_passed += isinstance(test, Integration)
        if type(test).__name__.lower() in self.per_package:
            self.per_package[type(test).__name__.lower()][0] += 1


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromName("__main__")
    result = unittest.TextTestRunner(verbosity=1, resultclass=GradeResult).run(suite)
    for name, (passed, total) in result.per_package.items():
        print(f"PACKAGE_TESTS {name}={passed}/{total}")
    print(f"JEV_INTEGRATION_TESTS={result.integration_passed}/{result.integration_total}")
    raise SystemExit(not result.wasSuccessful())
