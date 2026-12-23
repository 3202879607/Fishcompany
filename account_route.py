def resolve(routes, step, accounts, disabled):
    def valid_name(value):
        return type(value) is str and bool(value) and value == value.strip()

    if type(routes) is not dict or type(accounts) is not dict:
        raise ValueError
    if type(disabled) is not set or not valid_name(step):
        raise ValueError

    for mapping in (routes, accounts):
        for key, value in mapping.items():
            if not valid_name(key) or not valid_name(value):
                raise ValueError

    if routes.keys() != {
        "architecture", "implement", "selfcheck",
        "test", "acceptance", "review"
    }:
        raise ValueError
    if step not in routes or not all(model in accounts for model in routes.values()):
        raise ValueError
    if not all(valid_name(alias) for alias in disabled):
        raise ValueError
    if not disabled.issubset(accounts.values()):
        raise ValueError

    model = routes[step]
    alias = accounts[model]
    if alias in disabled:
        raise PermissionError
    return model, alias
