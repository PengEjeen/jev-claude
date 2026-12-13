"""Semantic-version parsing, ordering and range matching."""


def parse_version(text):
    raise NotImplementedError


def compare_versions(a, b):
    raise NotImplementedError


def satisfies(version, range_expr):
    raise NotImplementedError
