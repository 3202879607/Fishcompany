def schedule(graph, passed, failed):
    from graphlib import TopologicalSorter

    if not isinstance(graph, dict) or not graph:
        raise ValueError("invalid graph")
    if not all(isinstance(node, str) and node for node in graph):
        raise ValueError("invalid project ID")
    if not isinstance(passed, set) or not isinstance(failed, set):
        raise ValueError("invalid execution sets")
    executed = passed | failed
    if passed & failed or not executed.issubset(graph):
        raise ValueError("invalid execution state")

    for node, deps in graph.items():
        if not isinstance(deps, list):
            raise ValueError("invalid dependency list")
        if not all(isinstance(dep, str) and dep in graph for dep in deps):
            raise ValueError("unknown dependency")
        if len(deps) != len(set(deps)):
            raise ValueError("duplicate dependency")
        if node in executed and not passed.issuperset(deps):
            raise ValueError("unmet execution dependency")

    ready, blocked = [], []
    unavailable = failed.copy()
    for node in TopologicalSorter(graph).static_order():
        if node in executed:
            continue
        deps = graph[node]
        if not unavailable.isdisjoint(deps):
            blocked.append(node)
            unavailable.add(node)
        elif passed.issuperset(deps):
            ready.append(node)
    return sorted(ready), sorted(blocked)
