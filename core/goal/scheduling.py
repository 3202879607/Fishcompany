def ready(deps, done, busy):
    if type(deps) is not list or not 2 <= len(deps) <= 32:
        raise ValueError
    if type(done) is not set or type(busy) is not set:
        raise ValueError
    n = len(deps)
    def valid(i):
        return type(i) is int and 1 <= i <= n
    if not all(map(valid, done)) or not all(map(valid, busy)) or done & busy:
        raise ValueError
    graph = {}
    for i, row in enumerate(deps, 1):
        if type(row) is not list or not all(map(valid, row)):
            raise ValueError
        graph[i] = set(row)
        if i in graph[i] or len(graph[i]) != len(row):
            raise ValueError
        if (i in done or i in busy) and not graph[i] <= done:
            raise ValueError
    seen = set()
    while len(seen) < n:
        batch = {i for i, pre in graph.items() if i not in seen and pre <= seen}
        if not batch:
            raise ValueError
        seen.update(batch)
    return [i for i, pre in graph.items()
            if i not in done and i not in busy and pre <= done]
