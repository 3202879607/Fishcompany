def seats(mode, field, high, deep):
    if any(type(value) is not str or not value for value in (mode, field, high, deep)):
        raise ValueError
    if high == deep:
        raise ValueError
    if mode not in ("performance", "balanced", "economy"):
        raise ValueError
    if field not in ("backend", "frontend", "designer", "knowledge", "tester", "review"):
        raise ValueError

    quality = field in ("tester", "review")
    return {
        "implement": high if quality or mode != "economy" else deep,
        "test": high,
        "selfcheck": high if quality or mode == "performance" else deep,
    }
