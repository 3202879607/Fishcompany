"""One observed account window, in its original unit."""


def available(remaining, reserve, held, observed, expires, now):
    if any(type(x) is not int or x < 0 for x in (remaining, reserve, held, observed, expires, now)):
        return None
    if not observed <= now < expires:
        return None
    return max(0, remaining - reserve - held)
