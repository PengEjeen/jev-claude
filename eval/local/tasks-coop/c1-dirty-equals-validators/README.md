# c1-dirty-equals-validators

One CooperBench task ported to the local runner format (no benchmark infrastructure).

## Provenance

- Dataset: https://huggingface.co/datasets/CodeConflict/cooperbench-dataset, path
  `samuelcolvin_dirty_equals_task/task43/` (MIT). CooperBench: https://github.com/cooperbench/CooperBench.
- Base repo: https://github.com/samuelcolvin/dirty-equals at commit
  `593bcccf738ab8b724d7cb860881d74344171f5f` (MIT; `workspace/LICENSE`), from the GitHub tar.gz archive.
  Removed from the copy: `.github/`, `.codecov.yml`, `.pre-commit-config.yaml`.
- Features used: 1 (IsIP), 6 (IsCreditCard), 7 (IsHash), 9 (IsColor), of the 9 in task 43.
  `prompt.md` is the four `feature.md` texts verbatim plus a neutral closing paragraph.
- `hidden/tests/test_feature_{ip,credit_card,hash,color}.py`: the `tests.patch` additions of each
  feature, verbatim, one file per feature (original CooperBench scores features separately), with only
  the imports each needs. The base `tests/test_other.py` is untouched. `hidden/tests/conftest.py`
  prints the counts (below). `reference/dirty_equals/{__init__,_other}.py`: the gold
  patches of the four features applied to the base, with the shared header lines merged by hand
  (imports, `__init__` export line and `__all__`). New classes are appended at the end of `_other.py`.

## Why these features

Each is new functionality with its own validation logic, in the same file (`_other.py`) and sharing the
`__init__` exports and `__all__`. IsIP (ipaddress, version/netmask), IsCreditCard (Luhn plus issuer
detection), IsHash (per-algorithm hex lengths) and IsColor (hex/rgb/hsl formats) touch separate code
and need no shared helper, so the work is separable, but the integration points (imports, exports,
one test file) are shared. Features 2-5, 8 (MAC, Email, URL, Phone, Regex) were not needed; feature 1
adds `Omit` to the `_utils` import and feature 6 reorders it, a trivial merge.

## Scoring

Copy `hidden/` over the workspace, then run `task.json` `test_cmd`; reward is exit code 0 (all or
nothing over the whole `tests/` directory: 486 existing tests plus the four feature files, 218 new).
`test_cmd` adds `--continue-on-collection-errors` (an import error in one feature file must not stop the
others) and `env -u PYTHONPATH` (a ROS pytest plugin on this machine's PYTHONPATH aborts the whole run on
any collection error).

Per-feature quality: the verifier output ends with one line per feature, `FEATURE_TESTS <name>=<passed>/<total>`
(`ip`, `credit_card`, `hash`, `color`), and one `JEV_INTEGRATION_TESTS=<passed>/<total>` over the four (the
line `run.py` parses). A feature file that fails to import or collect counts as `0/1`. The usual
`-q` output also lists each failing test as `file::test`, one dots line per file. `test_docs.py` also executes the docstring examples of the code.

## Environment caveat

No packages are installed by this fixture. System python3 3.12 needs `pytest` and `pytz` (present).
`pytest_mock` (used only by the dataset's setup script) is not needed by any test and is absent.
On the unmodified base, `pyproject.toml` has `filterwarnings = "error"` and 5 tests fail for
environmental reasons: the unix-timestamp tests assume a UTC timezone, and `datetime.utcnow()` is
deprecated on Python 3.12. `test_cmd` therefore starts with `env TZ=UTC` and adds
`-W ignore:datetime.datetime.utcnow:DeprecationWarning`. Both only neutralise those environment
effects; no test is changed or skipped. With them the base passes 486/486. `prompt.md` tells the agent
that these datetime failures predate the task.

## Check

`PYTHONDONTWRITEBYTECODE=1 python3 -m unittest eval/local/tasks-coop/test_tasks.py -v`

## Environment match (native arm)

`eval/local/make_native_config.py` also writes `<dest>/.claude.json` with only the user-scope
`mcpServers` of `~/.claude.json` (option `--claude-json PATH`), so `stock-native` sees the same MCP tools
as `jev-on`. Server names and counts are printed, never values. Project-scoped servers and claude.ai
connectors (account state) are not copied.
