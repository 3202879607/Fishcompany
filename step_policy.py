from quality_routes import seats


def routes(mode, high, deep, local, field="backend"):
    # The legacy fourth argument stays for callers; local capacity belongs to knowledge.
    return {
        "architecture": high,
        **seats(mode,field,high,deep),
        "acceptance": high,
        "review": high,
    }
