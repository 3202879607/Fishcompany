_PROFESSIONS = frozenset({
    "backend", "frontend", "tester", "designer", "knowledge", "review",
})
_EMPLOYEES = _PROFESSIONS | {"planner", "ceo", "assistant", "coordinator", "service"}
_STEPS = frozenset({"architecture", "implement", "selfcheck", "test", "review"})


def identity(key: str) -> str:
    if not isinstance(key, str):
        raise ValueError("Invalid employee ID")
    if key in _EMPLOYEES:
        return key
    field, _, suffix = key.partition(".")
    if field in _PROFESSIONS:
        if suffix == "implement":
            return field
        if suffix == "test":
            return "tester"
    raise ValueError("Invalid employee ID")


def owner(field: str, step: str) -> str:
    if not isinstance(field, str) or field not in _PROFESSIONS:
        raise ValueError("Invalid field")
    if not isinstance(step, str) or step not in _STEPS:
        raise ValueError("Invalid step")
    if step == "test":
        return "tester"
    if step == "review":
        return "review"
    return field
