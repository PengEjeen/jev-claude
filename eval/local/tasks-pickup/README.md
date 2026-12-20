# Bookshop pickup benchmark

A single Opus 5.5 session and a JEV team receive the same pickup brief and the same copy of an existing Bookshop app. The API, customer pages and staff functions can be implemented separately. Acceptance tests join them through stock reservation, customer status, cancellation and collection.

## Plan the comparison

```bash
python3 eval/local/run.py \
  --tasks eval/local/tasks-pickup --out /tmp/jev-pickup-comparison \
  --parallel-team --model claude-opus-5-5 --runs 3 \
  --config-dir stock=/tmp/pickup-stock-config \
  --config-dir jev-on=/tmp/pickup-jev-config \
  --dry-run
```

Dry-run prints both commands without starting Claude or creating trials. To run the benchmark, use separate authenticated Claude Code configurations and install the JEV harness in the JEV configuration. Use a fresh output directory for each comparison. Omit `--dry-run` when ready to start the model calls. The runner alternates which arm goes first and runs trials one at a time. Parallelism occurs within each JEV trial.

The `stock` arm excludes user-level settings and disables the agent delegation tools. It is told to review its own diff and fix what it finds before reporting done, matching the review step the JEV lead gets from its policy. Neither arm runs Codex QA. The `jev-on` arm uses the installed harness's ordinary delegation rules. The JEV lead decides how to split the work and how many workers to call. The lead runs Opus 5.5 in both arms. JEV workers use the model configuration and routing of the installed harness. Use the same trial timeout and optional budget for both arms.

## Read the results

Each line shows the acceptance result, elapsed seconds through hidden verification, the total USD reported by Claude Code, integration tests passed out of total, the number of JEV builders started, and the observed peak of overlapping JEV builders. The runner stores the same measurements in each trial directory. `result.json` contains the binary acceptance reward and reported cost. `jev.json` contains the execution format and integration metrics. `verifier/test-output.txt` contains the outcomes of individual tests.

The team format is observed when the stream shows at least two JEV builders active at the same time. Each verified lifetime needs a task-start event tied to a builder call and a terminal notification. Reviewers and shell jobs do not count. Missing lifecycle events leave the format unverified. The summary counts every attempt, including JEV runs where no parallelism was observed. Compare the arms across all attempts and use the worker counts to see how the JEV lead delegated. The cost is the CLI's report for the session. Spend from separate tools that is absent from the CLI report is outside that figure.

## Check the task locally

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest eval/local/tasks-pickup/test_tasks.py -v
```

The fixture checks that the starter passes its existing-route smoke check and fails the missing pickup behavior. It also checks that the reference passes acceptance. Requests pass through the real HTTP handler using in-memory streams, so the checks require neither Claude nor a listening socket. The concurrency checks submit requests on separate threads. They exercise the stock and cancellation invariants, though thread scheduling can hide some races. The benchmark copies only `workspace/` before the model starts and overlays `hidden/` afterward. `reference/` is used by the local fixture checks.
