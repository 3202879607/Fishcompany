def merge(previous, incoming, now):
    result = previous.copy()
    for key, value in incoming.items():
        if value is None:
            continue
        if key in result and now < result[key][1]:
            continue
        result[key] = (value, now)
    return result
