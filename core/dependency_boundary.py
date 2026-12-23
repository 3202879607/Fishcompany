"""Compare repository-local static imports without executing candidate code."""
import ast
from functools import lru_cache


def new_cycles(before, after):
    added = after - before
    if not added:
        return []

    graph, reverse = {}, {}
    for src, dst in after:
        graph.setdefault(src, []).append(dst)
        reverse.setdefault(dst, []).append(src)

    seen, order = set(), []
    for node in graph:
        if node in seen:
            continue
        seen.add(node)
        stack = [(node, iter(graph[node]))]
        while stack:
            current, neighbors = stack[-1]
            neighbor = next(neighbors, None)
            if neighbor is None:
                order.append(current)
                stack.pop()
            elif neighbor not in seen:
                seen.add(neighbor)
                stack.append((neighbor, iter(graph.get(neighbor, ()))))

    component = {}
    for node in reversed(order):
        if node in component:
            continue
        component[node] = node
        stack = [node]
        while stack:
            current = stack.pop()
            for neighbor in reverse.get(current, ()):
                if neighbor not in component:
                    component[neighbor] = node
                    stack.append(neighbor)

    return sorted((u, v) for u, v in added if component[u] == component[v])


@lru_cache(maxsize=1024)
def imports(path, source):
    package = path.split("/")[:-1]
    targets = set()
    try:
        tree = ast.parse(source, filename=path)
    except (SyntaxError, ValueError) as error:
        raise ValueError(f"无法分析导入：{path}") from error
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            targets.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            parts = package[:len(package)-node.level+1] if node.level else []
            if node.module:
                parts = [*parts, node.module]
            base = ".".join(parts)
            targets.add(base)
            targets.update(base+"."+alias.name for alias in node.names)
    return targets


def edges(files):
    paths = {path[:-3].replace("/", ".").removesuffix(".__init__"):path
             for path in files if path.endswith(".py") and
             ("/" not in path or path.startswith(("businesses/","core/","data/","scripts/")))
             and not path.split("/")[-1].startswith("test_")}
    result = set()
    for name, path in paths.items():
        for target in imports(path, files[path]):
            while target:
                if target in paths and not (target == name and path.endswith("/__init__.py")):
                    result.add((name,target))
                target = target.rpartition(".")[0]
    return result


def check(before, after):
    violations = new_cycles(edges(before), edges(after))
    if violations:
        raise ValueError("新增循环依赖："+"；".join(f"{a} → {b}" for a,b in violations[:8]))
