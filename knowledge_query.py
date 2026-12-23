from copy import deepcopy
from datetime import date


class StaleBatch(ValueError):
    pass


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_day(day):
    if not isinstance(day, str):
        raise ValueError("invalid day")
    try:
        parsed = date.fromisoformat(day)
    except ValueError:
        raise ValueError("invalid day") from None
    if parsed.isoformat() != day:
        raise ValueError("invalid day")


def _validate_text(value, name):
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError(f"invalid {name}")


def query(view, kind, *, batch=None, day=None, role=None, url=None,
          offset=0, limit=50):
    if kind not in ("reports", "courses"):
        raise ValueError("invalid kind")

    if batch is not None and (not _is_int(batch) or batch <= 0):
        raise ValueError("invalid batch")

    if day is not None:
        _validate_day(day)

    if role is not None:
        if kind != "courses":
            raise ValueError("role is only allowed for courses")
        _validate_text(role, "role")

    if url is not None:
        _validate_text(url, "url")

    if not _is_int(offset) or offset < 0:
        raise ValueError("invalid offset")

    if not _is_int(limit) or not 1 <= limit <= 100:
        raise ValueError("invalid limit")

    active = view["active"]
    if batch is not None and batch != active:
        raise StaleBatch("stale batch")

    if kind == "reports":
        rows = (
            item
            for report_day in sorted(view["reports"], reverse=True)
            if day is None or report_day == day
            for item in view["reports"][report_day]["items"]
        )
    else:
        rows = (
            item
            for item in view["courses"]
            if day is None or any(
                report_id.startswith(day + "#")
                for report_id in item["reports"]
            )
            if role is None or any(
                field.partition(" / ")[0] == role
                for field in item["fields"]
            )
        )

    total = 0
    items = []
    end = offset + limit

    for row in rows:
        if url is not None and row["url"] != url:
            continue
        if offset <= total < end:
            items.append(deepcopy(row))
        total += 1

    return {
        "batch": active,
        "total": total,
        "items": items,
        "next": end if end < total else None,
    }
