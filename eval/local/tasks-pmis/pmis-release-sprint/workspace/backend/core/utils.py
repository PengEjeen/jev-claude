def iso(dt):
    """Timestamps are ISO-8601 UTC with a trailing Z."""
    return dt.isoformat().replace("+00:00", "Z")


def user_out(u):
    return {"id": u.id, "username": u.username, "name": u.first_name}
