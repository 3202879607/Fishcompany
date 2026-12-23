def has_table(db, name):
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Table name must be a non-blank string")
    return db.execute(
        "SELECT 1 FROM main.sqlite_master "
        "WHERE type = 'table' AND rootpage > 0 "
        "AND name = ? COLLATE BINARY LIMIT 1",
        (name,),
    ).fetchone() is not None
