"""Validate the explicit upload scope; omitted fields select the legacy path."""


def scope(target, expected, actual):
    if target is None and expected is None:
        return None
    if type(target) is not str or target not in ("shanghai", "seoul"):
        raise ValueError("请核对登记服务器")
    if type(expected) is not str or type(actual) is not str:
        raise ValueError("缺少包摘要")
    if expected != actual or len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        raise ValueError("请核对登记服务器与完整包摘要")
    return target
