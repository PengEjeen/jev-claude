def validate(pattern):
    """Accept an exact name, 'prefix.*' (prefix without '*'), or '*'."""
    if not pattern:
        raise ValueError("empty pattern")
    if pattern == "*":
        return
    body = pattern[:-2] if pattern.endswith(".*") else pattern
    if "*" in body or (pattern.endswith(".*") and not body):
        raise ValueError("bad pattern %r" % pattern)


def matches(pattern, name):
    if pattern == "*":
        return True
    if pattern.endswith(".*"):
        prefix = pattern[:-1]  # keeps the dot
        return name.startswith(prefix) and len(name) > len(prefix)
    return pattern == name
