def _validate_name(value):
    if type(value) is not str or not value or value != value.strip():
        raise ValueError


def _validate_positive_int(value):
    if type(value) is not int or value <= 0:
        raise ValueError


def _validate_text(value):
    if type(value) is not str or not value.strip():
        raise ValueError


def _validate_tuple(value, length):
    if type(value) is not tuple or len(value) != length:
        raise ValueError


def _validate_identity(value):
    _validate_tuple(value, 4)
    project, matter, session, generation = value
    _validate_name(project)
    _validate_name(matter)
    _validate_name(session)
    _validate_positive_int(generation)


def _validate_reference(owner, key, version):
    _validate_identity(owner)
    _validate_name(key)
    _validate_positive_int(version)


def visible(rows, reader, grants, query):
    if type(rows) is not list or type(grants) is not set:
        raise ValueError

    _validate_identity(reader)
    _validate_text(query)

    seen = set()
    for row in rows:
        _validate_tuple(row, 4)
        owner, key, version, body = row
        _validate_reference(owner, key, version)
        if body is not None:
            _validate_text(body)
        reference = (owner, key, version)
        if reference in seen:
            raise ValueError
        seen.add(reference)

    for grant in grants:
        _validate_tuple(grant, 4)
        owner, key, version, grantee = grant
        _validate_reference(owner, key, version)
        _validate_identity(grantee)

    latest = {}
    for row in rows:
        owner, key, version, body = row
        group = (owner, key)
        if group not in latest or version > latest[group][2]:
            latest[group] = row

    needle = query.casefold()
    result = []
    for group in sorted(latest):
        row = latest[group]
        owner, key, version, body = row
        if body is None:
            continue
        if owner != reader and (owner, key, version, reader) not in grants:
            continue
        if needle in body.casefold():
            result.append(row)

    return result
