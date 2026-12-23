from duty_catalog import REPORT_ROLES


def check_other(role, special):
    if type(role) is not str or role not in REPORT_ROLES or special is not False:
        raise ValueError("临时报告只限普通交办的设计鱼、前端鱼和后端鱼")
