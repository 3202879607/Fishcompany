def compare(expected, actual, state):
    if not isinstance(state, str) or state not in (
        "ready", "restricted", "unavailable", "partial"
    ):
        raise ValueError("Invalid state")
    for names in (expected, actual):
        if not isinstance(names, list):
            raise ValueError("Expected a list")
        if any(not isinstance(name, str) or not name for name in names):
            raise ValueError("Invalid catalog name")
        if len(set(names)) != len(names):
            raise ValueError("Duplicate catalog name")
    if state != "ready":
        return {"status": state}
    before, after = set(expected), set(actual)
    return {
        "status": "match" if before == after else "changed",
        "added": sorted(after - before),
        "missing": sorted(before - after),
    }
