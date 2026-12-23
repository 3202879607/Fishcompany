def counts(total, children):
    if type(total) is not int or not 1 <= total <= 32:
        raise ValueError
    if type(children) is not list or len(children) > total:
        raise ValueError
    if any(type(child) is not str or not child.strip() for child in children):
        raise ValueError
    received = len(children)
    if len(set(children)) != received:
        raise ValueError
    return received, total - received
