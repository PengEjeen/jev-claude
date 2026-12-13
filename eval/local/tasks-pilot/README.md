# Pilot task set (14 original tasks)

Format: see `eval/local/README.md`. Each task directory has `task.json`, `workspace/`
(what the agent starts with), `hidden/` (copied over the workspace after the agent
finishes) and `reference/` (a correct solution laid out so that copying it over the
workspace solves the task; never shown to the agent). Python 3.9, standard library only,
`unittest`, deterministic, each task's tests run in well under 10 seconds.

| id | type | what it exercises | files touched by the reference |
|---|---|---|---|
| s1-interval-set | single-file, implement | half-open interval set: merge touching ranges, split on remove, gaps, validation | `intervals.py` |
| s2-expr-eval | single-file, implement | precedence-climbing evaluator: right-associative `^`, unary minus below `^`, error types, int/float result | `calc.py` |
| s3-text-table | single-file, fix/rewrite | text table: header widths, alignment (centre rounding), truncation, no trailing spaces, validation | `table.py` |
| s4-ttl-cache | single-file, implement | LRU + TTL cache with injected clock: inclusive expiry, expired-before-LRU eviction, recency rules | `cache.py` |
| s5-semver-range | single-file, implement | semver precedence (prerelease ladder), `^` `~` ranges, `\|\|`, prerelease inclusion rule | `semrange.py` |
| m1-inventory-reservations | multi-file, feature | reserved stock across item model, store rules and reports | `inv/items.py`, `inv/store.py`, `inv/reports.py` |
| m2-config-append | multi-file, feature | `+=` append operator across parsing, nested-key application and layered loading | `cfg/parser.py`, `cfg/nesting.py`, `cfg/api.py` |
| m3-bus-patterns | multi-file, feature | wildcard subscriptions, priorities, tokens/unsubscribe, snapshot at publish | `bus/patterns.py` (new), `bus/registry.py`, `bus/dispatcher.py` |
| m4-ledger-categories | multi-file, feature | optional 4th CSV column carried through parsing, summary and report | `ledger/entries.py`, `ledger/summary.py`, `ledger/report.py` |
| m5-sched-soft-deps | multi-file, feature | soft dependencies honoured consistently by ordering, cycle check and timing | `sched/task.py`, `sched/graph.py`, `sched/plan.py` |
| i1-multicurrency-discount | investigate-then-fix | symptom names totals/discount/currency; cause is a shared mutable list in a grouping helper | `orders/grouping.py` |
| i2-latency-report | investigate-then-fix | symptom names report numbers; cause is a duration regex in the log parser | `logstats/parse.py` |
| r1-retry-question | read-only control | answer a question about retry code without touching any file (reward 1 = untouched) | none (`reference/.keep`) |
| r2-cache-question | read-only control | answer a question about a cache without touching any file (reward 1 = untouched) | none (`reference/.keep`) |

For the `r` tasks the check is inverted: the test passes only if every workspace file is
byte-identical to the original, no file was added and none was removed. The control
checks file content (SHA-256) and the set of files only, not inode or mode: hard links
and permission bits are out of scope.

## Checks

```
python3 -m unittest eval/local/tasks-pilot/test_tasks.py -v
```

works on temporary copies and never modifies the task directories. Skipped tests do not
count as run. On the untouched workspace at least one hidden test must fail or error
inside a test method of a hidden test class; errors at import time or in `setUp`,
`setUpClass` or `setUpModule` do not count.

## Known limits

These are accepted and not checked:

- Leak detection for `i` prompts covers file paths and module names, not function names.
- Leak detection does not look inside `__pycache__` and does not compare files that have
  the same path in two parts.
- Grading language in prompts is detected only through the fixed word list in
  `test_tasks.py`.
- The `r` controls ignore hard links and permission bits (content and file set only).

## Dry run of the set

```
python3 eval/local/run.py --tasks eval/local/tasks-pilot --out <dir> --model claude-sonnet-5-5 --dry-run
```
