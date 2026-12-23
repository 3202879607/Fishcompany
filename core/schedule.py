from graphlib import TopologicalSorter


def ready(graph, done):
    if not isinstance(graph, dict) or not isinstance(done, (set, frozenset)):
        raise ValueError("Invalid graph or done")
    for name, deps in graph.items():
        if not isinstance(name, str) or not name or not isinstance(deps, list):
            raise ValueError("Invalid step or prerequisites")
        for dep in deps:
            if not isinstance(dep, str) or not dep or dep not in graph:
                raise ValueError("Invalid or missing prerequisite")
    if any(not isinstance(name, str) or not name or name not in graph for name in done):
        raise ValueError("Invalid or unknown completed step")
    TopologicalSorter(graph).prepare()
    for name in done:
        if not done.issuperset(graph[name]):
            raise ValueError("Incomplete prerequisite")
    return [name for name, deps in graph.items()
            if name not in done and done.issuperset(deps)]
