# Large warehouse benchmark

A single Opus 5.5 session and a JEV team receive the same multi-currency brief and the same copy of a large Warehouse app (about 1 MB of Python, six domain packages of roughly 170,000 characters each, far more than one context can hold comfortably). The six parts of the feature touch disjoint new files in separate packages and meet only in a small shared currency helper that the prompt specifies, so parallel workers need no coordination. Each part depends on conventions found only inside its own package (tax rounding mode, per-carrier native tables, restocking rules, report column layout, valuation population, discount tiers). The task measures whether splitting the reading and editing across workers beats one agent carrying everything.

## Plan the comparison

```bash
python3 eval/local/run.py \
  --tasks eval/local/tasks-large --out /tmp/jev-large-comparison \
  --parallel-team --model claude-opus-5-5 --runs 3 \
  --config-dir stock=/tmp/large-stock-config \
  --config-dir jev-on=/tmp/large-jev-config \
  --dry-run
```

Dry-run prints both commands without starting Claude. Omit `--dry-run` to start the model calls; see `eval/local/tasks-pickup/README.md` for the arm setup and how to read the results (acceptance, seconds, cost, `JEV_INTEGRATION_TESTS=<passed>/<total>`, builder counts).

## Regenerate and check

The workspace is generated, deterministic output; it is committed so the runner can copy it.

```bash
python3 eval/local/tasks-large/generate.py
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest eval/local/tasks-large/test_tasks.py -v
```

The fixture checks that the starter passes its own tests and fails acceptance (`JEV_INTEGRATION_TESTS=0/3`), that the reference overlay passes (`3/3`), that every package stays above its size threshold, and that two generator runs give identical bytes. `reference/` holds only the new files of a correct solution.

## w2-warehouse-audit (discovery and many edits)

Same warehouse codebase as w1, but the prompt names no file, function or count. It defines a shared `warehouse.core.audit.record(...)` helper and two behavior rules (audit exactly once per successful change of a stored money/stock record, never on failure or no-op; reject negative amounts with `ValueError` before changing anything). The agent has to find the qualifying operations itself: 54 sites in 53 files across all six packages, written in 17 code shapes (direct mutation, helper call, loop over lines, early return, try/except, class methods, module-level state, dispatch table, dry-run flag, no-op set, create, remove, prune, nested, FIFO batches), next to 24 look-alike distractors (getters, previews, formatting, journals, copies, read-only checks) that must stay silent. A single context has to read and edit most of 1 MB of code.

```bash
python3 eval/local/tasks-large/generate_w2.py
python3 eval/local/run.py --tasks eval/local/tasks-large --only 'w2*' --out /tmp/w2 --parallel-team --model claude-opus-5-5 --runs 3 --dry-run
```

`generate_w2.py` builds the w1 workspace, appends the sites and distractors from one site table, and writes the matching `reference/` (full text of the 53 edited modules plus `warehouse/core/audit.py` and a test), `hidden/tests/audit_sites.py` (behavior spec per site) and `task.json`. `hidden/tests/grade_audit.py` is hand-written: one test per site and per distractor, grouped per package (`PACKAGE_TESTS <pkg>=<passed>/<total>`), and three cross-package scenarios that give `JEV_INTEGRATION_TESTS=<passed>/3`. Both tasks are checked by `test_tasks.py`.
