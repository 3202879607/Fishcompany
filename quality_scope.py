import re


_DIGEST = re.compile(r"[0-9a-f]{64}")


def _valid_name(name):
    return (
        isinstance(name, str)
        and name.isprintable()
        and name not in ("", ".", "..")
        and not any(c in name for c in ("/", "\\", "\x00", ":"))
    )


def _validate(snapshot):
    if not isinstance(snapshot, dict):
        raise ValueError("invalid snapshot")
    for path, digest in snapshot.items():
        if not isinstance(path, str) or not all(
            _valid_name(part) for part in path.split("/")
        ):
            raise ValueError(f"invalid path: {path!r}")
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
            raise ValueError(f"invalid digest: {path!r}")


def _scope(areas, deps):
    if not isinstance(areas, (set, frozenset)) or not areas:
        return None
    if not isinstance(deps, dict) or not areas.issubset(deps):
        return None
    for name, direct in deps.items():
        if (
            not _valid_name(name)
            or not isinstance(direct, (set, frozenset))
            or not direct.issubset(deps)
        ):
            return None

    scope = set(areas)
    pending = list(scope)
    while pending:
        for dependency in deps[pending.pop()]:
            if dependency not in scope:
                scope.add(dependency)
                pending.append(dependency)
    return scope


def affected(before, after, areas, deps):
    _validate(before)
    _validate(after)
    scope = _scope(areas, deps)
    result = []
    for path in before.keys() | after.keys():
        if before.get(path) == after.get(path):
            continue
        parts = path.split("/", 2)
        if (
            scope is not None
            and len(parts) == 3
            and parts[0] == "businesses"
            and parts[1] in deps
            and parts[1] not in scope
        ):
            continue
        result.append(path)
    return sorted(result)
