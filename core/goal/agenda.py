def prioritize(items):
    groups = (
        ("reconcile",),
        ("inspect", "review"),
        ("change", "compare", "supply"),
        ("start", "drive", "team"),
        ("hold", "wait", "worker", "schedule", "paused"),
        ("stopped", "history", "task_accepted"),
    )
    ranks = {action: i for i, group in enumerate(groups) for action in group}
    if not isinstance(items, list):
        raise ValueError("items must be a list")
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("item must be a dict")
        name, action, failures = map(item.get, ("name", "action", "failures"))
        if not isinstance(name, str) or not name or name in seen:
            raise ValueError("invalid or duplicate name")
        if not isinstance(action, str) or action not in ranks:
            raise ValueError("invalid action")
        if not isinstance(failures, list) or not all(isinstance(f, str) for f in failures):
            raise ValueError("invalid failures")
        seen.add(name)
    return sorted(items, key=lambda x: (ranks[x["action"]], -len(x["failures"]), x["name"]))
