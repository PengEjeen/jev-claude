import unittest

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
