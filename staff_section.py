def section(key):
    if not isinstance(key, str):
        raise ValueError
    if key in ("tester", "review"):
        return "独立验收与回审"
    if key in ("backend", "frontend", "knowledge", "designer"):
        return "专业岗位"
    if key in ("planner", "ceo", "assistant", "coordinator", "service"):
        return "统筹与协作"
    raise ValueError
