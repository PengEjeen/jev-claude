"""Append-only audit trail for state-changing operations."""
import copy

LOG = []


def record(action, entity, entity_id, before, after):
    LOG.append({"action": action, "entity": entity, "entity_id": entity_id,
                "before": copy.deepcopy(before), "after": copy.deepcopy(after)})
