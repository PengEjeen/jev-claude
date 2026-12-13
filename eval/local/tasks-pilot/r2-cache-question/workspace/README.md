# kv

A key-value service with a read cache in front of a store.

- `kv/store.py` - `Store`, the source of truth
- `kv/cache.py` - `ReadCache`, remembers values returned by the store
- `kv/api.py` - `Service`, the public API: `get`, `put`, `delete`, `rename`

Run the tests with `python3 -m unittest -q`.
