# logstats

Latency statistics per endpoint from an access log.

Log line format: `TIMESTAMP METHOD PATH STATUS DURATION`, for example
`2024-03-05T10:15:30 GET /search 200 250ms`. Fields are separated by one or more spaces;
leading and trailing whitespace of a line is ignored; blank lines are skipped.

DURATION is one or more digits, optionally followed by a dot and one or more digits, then
immediately `ms` or `s`, with nothing before or after it (`250ms`, `12.5ms`, `3s`, `1.5s`).
Any other text there is invalid and `parse_duration` raises ValueError.

- `logstats/records.py` - the `Record` type
- `logstats/parse.py` - log lines to records
- `logstats/percentile.py` - nearest-rank percentiles
- `logstats/aggregate.py` - per-path statistics (status >= 500 counts as an error)
- `logstats/render.py` - the text report

Run the tests from the project root:

    python3 -m unittest -q
