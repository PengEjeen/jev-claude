# retry

Small helper that calls a function again when it fails with a temporary error.

- `retry/errors.py` - `GiveUp`
- `retry/policy.py` - `RetryPolicy`: how many calls, which errors, how long to wait
- `retry/runner.py` - `run(fn, policy, sleep)`

Run the tests with `python3 -m unittest -q`.
