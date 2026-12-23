def index(owners, pairs):
    def valid_id(value):
        return isinstance(value, str) and bool(value) and value == value.strip()

    if not isinstance(owners, list) or not owners or not isinstance(pairs, list):
        raise ValueError
    resources = {}
    for owner in owners:
        if not valid_id(owner) or owner in resources:
            raise ValueError
        resources[owner] = set()
    for pair in pairs:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError
        owner, resource = pair
        if not valid_id(owner) or owner not in resources or not valid_id(resource):
            raise ValueError
        resources[owner].add(resource)
    return {owner: sorted(items) for owner, items in resources.items()}
