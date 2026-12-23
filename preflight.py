def validate(*, expected, current, seats, target):
    if type(expected) is not str or type(current) is not str:
        raise ValueError("fingerprint type")
    if len(expected) != 64 or len(current) != 64:
        raise ValueError("fingerprint length")
    hexdigits = "0123456789abcdef"
    for value in (expected, current):
        for ch in value:
            if ch not in hexdigits:
                raise ValueError("fingerprint charset")
    if expected != current:
        raise ValueError("fingerprint mismatch")
    if type(target) is not str or target not in ("implement", "test"):
        raise ValueError("target")
    if type(seats) is not dict:
        raise ValueError("seats type")
    if len(seats) != 2:
        raise ValueError("seats keys")
    if "implement" not in seats or "test" not in seats:
        raise ValueError("seats keys")
    implement = seats["implement"]
    test = seats["test"]
    if type(implement) is not str or type(test) is not str:
        raise ValueError("seat status type")
    if target == "implement":
        if implement != "已派发" or test != "已派发":
            raise ValueError("implement not authorized")
    else:
        if test != "已派发" or implement != "已答复":
            raise ValueError("test not authorized")
    return None
