def next_step(flows: int, checked: int, signed: int) -> str:
    if any(type(value) is not int for value in (flows, checked, signed)):
        raise ValueError
    if not 0 <= signed <= checked <= flows:
        raise ValueError
    if flows == 0:
        return "先核对分工与契约，再登记专业流程。"
    if checked < flows:
        return "核对未自查流程，补齐自查回执。"
    if signed < flows:
        return "核对未签署流程的独测与集成验证回执，再复核签署。"
    return "核对项目独立验收与回审凭据，齐备后提交所有者审阅。"
