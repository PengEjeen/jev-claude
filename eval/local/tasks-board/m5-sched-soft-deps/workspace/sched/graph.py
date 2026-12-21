def check(tasks):
    """Raise ValueError for duplicate ids or dependencies on unknown tasks."""
    ids = set()
    for t in tasks:
        if t.id in ids:
            raise ValueError("duplicate task %s" % t.id)
        ids.add(t.id)
    for t in tasks:
        for d in t.deps:
            if d not in ids:
                raise ValueError("%s depends on unknown task %s" % (t.id, d))


def order(tasks):
    """Task ids so that every task comes after its dependencies.

    Among tasks that are ready at the same time the smallest id goes first.
    Raises ValueError on a cycle.
    """
    check(tasks)
    waiting = {t.id: set(t.deps) for t in tasks}
    result = []
    while waiting:
        ready = sorted(i for i, deps in waiting.items() if not deps)
        if not ready:
            raise ValueError("dependency cycle among %s" % sorted(waiting))
        nxt = ready[0]
        result.append(nxt)
        del waiting[nxt]
        for deps in waiting.values():
            deps.discard(nxt)
    return result
