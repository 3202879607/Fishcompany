NORMAL_LIMIT = 4096
MAX_LIMIT = 20480
OFFICIAL_DEFAULT = 131072
CEILING = 393216


def configured(db=None):
    if db is not None and db.execute("SELECT 1 FROM sqlite_master WHERE name='resource_profiles'").fetchone():
        row=db.execute("SELECT cap FROM resource_profiles ORDER BY version DESC LIMIT 1").fetchone()
        if row and row[0] is not None:
            if type(row[0])!=int or not NORMAL_LIMIT<=row[0]<=CEILING:
                raise ValueError("资源中心上限无效")
            return row[0]
    return OFFICIAL_DEFAULT


def output_limit(role, step, alias, maximum=False,db=None):
    if alias=="official" and maximum is True:
        return configured(db)
    if alias == "official" and role == "backend" and step == "selfcheck":
        return MAX_LIMIT
    return NORMAL_LIMIT


def request_limit(maximum, requested=None,db=None):
    if requested is None:
        return configured(db) if maximum is True else NORMAL_LIMIT
    if type(requested) is not int or not (NORMAL_LIMIT<=requested<=CEILING if maximum is True else requested in (NORMAL_LIMIT,MAX_LIMIT)):
        raise ValueError("输出上限无效")
    return requested
