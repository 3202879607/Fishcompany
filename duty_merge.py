def merge(base, plan):
    def index(rows):
        result = {}
        for row in rows:
            key = row.get("id")
            if not isinstance(key, str) or not key or key in result:
                raise ValueError("Invalid or duplicate id")
            result[key] = row.copy()
        return result

    merged = index(base)
    merged.update(index(plan))
    return list(merged.values())
