from util.dates import weeks_between


def weeks_left(deadline, today):
    return max(weeks_between(today, deadline), 0)


def describe(deadline, today):
    n = weeks_left(deadline, today)
    if n == 0:
        return "this week"
    if n == 1:
        return "next week"
    return "in %d weeks" % n
