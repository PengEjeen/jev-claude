from datetime import timedelta


def add_days(d, n):
    return d + timedelta(days=n)


def is_weekend(d):
    return d.weekday() >= 5


def week_start(d):
    return d - timedelta(days=d.isoweekday() % 7)


def week_end(d):
    return week_start(d) + timedelta(days=6)


def same_week(a, b):
    return week_start(a) == week_start(b)


def weeks_between(a, b):
    return (week_start(b) - week_start(a)).days // 7
