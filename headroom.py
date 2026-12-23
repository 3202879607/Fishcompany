def headroom(remaining=None, owner=None, critical=None, held=None, important=None):
    if type(remaining) is not list or len(remaining) != 2:
        return None
    if type(important) is not bool:
        return None
    if any(type(x) is not int or not 0 <= x <= 100
           for x in (*remaining, owner, critical, held)):
        return None
    return max(0, min(remaining) - owner - held - (0 if important else critical))
