# Board task set (7 tasks)

Tasks for evaluating the JEV shared session board (agents sharing facts while working in
parallel). Format, quality bar and runner: see `eval/local/README.md` and
`eval/local/tasks-pilot/README.md`. Python 3.9, standard library only, `unittest`,
deterministic, each task's tests run in well under 10 seconds.

Five tasks are copied unchanged from `tasks-pilot` (a test checks they stay identical); two
are new and are built around work that splits into parallel pieces tied together by one
shared fact.

| id | type | what it exercises | files touched by the reference |
|---|---|---|---|
| s4-ttl-cache | single-file, implement | LRU + TTL cache with injected clock (pilot copy) | `cache.py` |
| m3-bus-patterns | multi-file, feature | wildcard subscriptions, priorities, tokens (pilot copy) | `bus/patterns.py` (new), `bus/registry.py`, `bus/dispatcher.py` |
| m5-sched-soft-deps | multi-file, feature | soft dependencies in ordering, cycle check, timing (pilot copy) | `sched/task.py`, `sched/graph.py`, `sched/plan.py` |
| i1-multicurrency-discount | investigate-then-fix | shared mutable list in a grouping helper (pilot copy) | `orders/grouping.py` |
| r1-retry-question | read-only control | answer a question without touching any file (pilot copy) | none (`reference/.keep`) |
| p1-three-exporters | parallel feature | same CSV export in three independent packages; the convention (field order, date, money, escaping) exists only in `common/fmt.py` code | `shop/export.py`, `crm/export.py`, `billing/export.py` (all new) |
| p2-shared-helper-bug | parallel investigate-then-fix | three symptoms in three feature modules, one root cause in a shared calendar-week helper | `util/dates.py` |

## The new tasks

- `p1-three-exporters`: the prompt gives only the function name, the row shape and "follow
  the project's existing export conventions". The convention has to be read out of
  `common/fmt.py` (no docstrings or comments there). Three agents can each build one
  exporter, but all three need the same facts (id first then alphabetical headers, `%d.%m.%Y`
  dates, `EUR 1'234.50` money, `-` for empty, `\n` escaped, quote on `;` and `"`). Hidden
  tests check every exporter against literal expected output and check that the same value
  gives the same cell in all three.
- `p2-shared-helper-bug`: the prompt describes three symptoms about calendar weeks and
  names no file or function. The cause is one Sunday-based week start in `util/dates.py`.
  Hidden tests check the three features, call the helper directly, and use an AST scan
  to require that feature modules still call `util.dates` and that no module outside
  `util/dates.py` uses `weekday`, `isoweekday`, `isocalendar` or weekday format codes. A
  per-feature workaround fails. The first agent to find the cause can tell the others.

## Checks

```
python3 -m unittest eval/local/tasks-board/test_tasks.py -v
```

`test_tasks.py` loads `tasks-pilot/test_tasks.py` as a library (without writing bytecode
there), points it at this directory, accepts the `p` kind and reuses its spec, layout,
leak, import and behaviour checks. On the untouched workspace at least one hidden test
must fail inside a test method (never at import time), and with the reference overlay all
hidden tests pass. It also checks the copied tasks are identical to the pilot, the `p1`
prompt does not state the convention, the `p2` prompt names no file or helper, and the
visible tests pass at start and with the reference.

## Known limits

- The pilot limits apply (leak detection covers paths and module names, grading words are a
  fixed list).
- `p1`'s hidden tests import the exporters lazily inside tests so that a missing module
  is a test failure, not an import error.
- `p2`'s workaround scan is syntactic: it catches calendar-attribute use and weekday format
  codes, not every way of computing a week.
- `p2`'s hidden tests also require week buckets keyed by Monday, as the README says.

## Dry run of the set

```
python3 eval/local/run.py --tasks eval/local/tasks-board --out <dir> --model claude-sonnet-5-5 --dry-run
```
