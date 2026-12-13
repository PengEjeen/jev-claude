from .graph import order, prerequisites


def schedule(tasks):
    """{task id: (start, end)} with unlimited workers; a task starts when all
    its dependencies have ended (or at 0 when it has none)."""
    by_id = {t.id: t for t in tasks}
    ids = set(by_id)
    times = {}
    for tid in order(tasks):
        t = by_id[tid]
        start = max((times[d][1] for d in prerequisites(t, ids)), default=0)
        times[tid] = (start, start + t.duration)
    return times


def makespan(tasks):
    times = schedule(tasks)
    return max((end for _, end in times.values()), default=0)
