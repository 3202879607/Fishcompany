import re

def valid_id(value):
    return (type(value) is str and 1 <= len(value) <= 120
            and ".." not in value
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]*", value) is not None)
