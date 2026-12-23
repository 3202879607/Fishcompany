from quality_scope import affected


def evaluate(base, draft, live, areas, deps):
    changes = affected(base, draft, set(), deps)
    external = affected(base, live, set(), deps)

    scope = set(areas)
    if not scope or not scope.issubset(deps):
        scope.clear()
    else:
        for path in changes:
            parts = path.split("/", 2)
            if (
                len(parts) != 3
                or parts[0] != "businesses"
                or not parts[2]
                or parts[1] not in deps
            ):
                scope.clear()
                break
            scope.add(parts[1])

    return {
        "changes": changes,
        "conflicts": sorted(set(changes).intersection(external)),
        "affected": affected(base, live, scope, deps) if scope else external,
    }