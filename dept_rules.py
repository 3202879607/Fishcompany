"""Department and step overrides for ordinary professional assignments."""

_DEPARTMENTS = {
    "backend": "dev", "frontend": "dev", "designer": "dev", "knowledge": "knowledge",
}
_FIXED_ROLES = {"tester", "review"}
_FIXED_STEPS = {"architecture", "test", "acceptance", "review"}
PREPARATION = {"understand":"理解项目", "research":"社区研读"}
_STEPS = {"implement", "selfcheck", *PREPARATION}
_MODES = {"performance", "balanced", "economy"}
_MODELS = {"gpt", "ds"}

_ALLOWED = {department: _MODES for department in _DEPARTMENTS.values()}
_ALLOWED.update({
    f"{role}.{step}": _MODELS
    for role in _DEPARTMENTS
    for step in _STEPS
})


def validate(config):
    if type(config) is not dict:
        raise ValueError("部门配置须为对象")
    for key, value in config.items():
        if type(key) is not str or key not in _ALLOWED:
            raise ValueError("未知部门或步骤")
        if type(value) is not str or value not in _ALLOWED[key]:
            raise ValueError("无效档位或模型")


def resolve(config, mode, role, step):
    validate(config)
    if type(mode) is not str or mode not in _MODES:
        raise ValueError("无效模式")
    if type(role) is not str or (role not in _DEPARTMENTS and role not in _FIXED_ROLES):
        raise ValueError("无效岗位")
    if type(step) is not str or (step not in _STEPS and step not in _FIXED_STEPS):
        raise ValueError("无效步骤")
    if role in _FIXED_ROLES or step in _FIXED_STEPS:
        return "gpt"
    key = f"{role}.{step}"
    if key in config:
        return config[key]
    if step in PREPARATION:
        return "gpt"
    effective_mode = config.get(_DEPARTMENTS[role], mode)
    if effective_mode == "economy" or (effective_mode == "balanced" and step == "selfcheck"):
        return "ds"
    return "gpt"
