# planner

Small planning tool built on calendar weeks.

- `util/dates.py` - day arithmetic and calendar-week helpers
- `timesheets/weekly.py` - hours per calendar week
- `tasks/due.py` - tasks due in the current week
- `planning/horizon.py` - whole weeks left until a deadline

A calendar week runs from Monday to Sunday. Weekly hour totals are a dict keyed by
the Monday of each week. "Due this week" means the due day is in the same calendar
week as today. Weeks left is the number of calendar-week boundaries between today
and the deadline (never negative).

Run the tests from the project root:

    python3 -m unittest -q
