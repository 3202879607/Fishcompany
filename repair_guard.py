"""Bounded retry for read-only probes and advisory receipt classification."""
from subprocess import TimeoutExpired


def probe(read):
    try:
        return read()
    except TimeoutExpired:
        return read()


def receipt(mandated, stored, current):
    if not mandated:
        return "legacy"
    if stored is None or stored == "":
        return "missing"
    if isinstance(current, str) and current and stored == current:
        return "match"
    return "stale"
