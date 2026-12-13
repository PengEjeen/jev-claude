# bus

An in-process event bus.

- `bus/events.py` - the `Event` record
- `bus/registry.py` - `Registry`, the list of subscriptions
- `bus/dispatcher.py` - `Dispatcher`, the public subscribe / publish API

Run the tests from the project root:

    python3 -m unittest -q
