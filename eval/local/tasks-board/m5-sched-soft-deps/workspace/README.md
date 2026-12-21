# sched

Plans a set of tasks with dependencies.

- `sched/task.py` - the `Task` record
- `sched/graph.py` - validation and a deterministic execution order
- `sched/plan.py` - start/end times assuming unlimited parallel workers

Run the tests from the project root:

    python3 -m unittest -q
