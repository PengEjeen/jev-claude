# cfg

Layered configuration files in `key = value` form.

- `cfg/parser.py` - turns file text into `(key, value)` pairs
- `cfg/nesting.py` - turns dotted keys (`db.host`) into nested dicts
- `cfg/merge.py` - recursive dict merge
- `cfg/api.py` - `load(*layers)`: later layers override earlier ones

Run the tests from the project root:

    python3 -m unittest -q
