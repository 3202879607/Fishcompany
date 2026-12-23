import re


def required(scope, action, sources):
    if type(scope) is not str or scope not in ("full", "collector", "stopped", "live"):
        raise ValueError
    if type(action) is not str or action not in ("backup", "check", "recover"):
        raise ValueError
    if action == "recover" and scope != "full":
        raise ValueError
    if type(sources) is not tuple or bool(sources) != (action == "backup"):
        raise ValueError

    seen = set()
    for source in sources:
        if (
            type(source) is not str
            or re.fullmatch(r"[a-z][a-z0-9_.-]{0,55}", source) is None
            or ".." in source
            or source == "hermes.dialogue"
            or source in seen
        ):
            raise ValueError
        seen.add(source)

    result = [
        "managed.device.mac",
        "managed.disk.archive",
        f"managed.tool.manual.{scope}-{action}",
    ]
    if action == "backup":
        result.append("managed.disk.work")
        result.extend(f"managed.database.{source}" for source in sources)

    return tuple(sorted(result))
