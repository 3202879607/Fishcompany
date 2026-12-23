_FIELDS = ("source", "data", "runtime", "rollback", "independent")


def blockers(required, evidence) -> list[str]:
    if not isinstance(required, list) or not required:
        raise ValueError("required must be a non-empty list")

    seen = set()
    for capability in required:
        if (
            not isinstance(capability, str)
            or not capability
            or capability != capability.strip()
            or capability in seen
        ):
            raise ValueError("invalid or duplicate capability ID")
        seen.add(capability)

    if not isinstance(evidence, dict):
        raise ValueError("evidence must be a dict")

    for capability, record in evidence.items():
        if (
            not isinstance(capability, str)
            or capability not in seen
            or not isinstance(record, dict)
        ):
            raise ValueError("invalid evidence entry")

    result = []
    for capability in required:
        record = evidence.get(capability, {})
        failed = [key for key in _FIELDS if record.get(key) is not True]
        if failed:
            result.append(f"{capability}:{','.join(failed)}")
    return result
