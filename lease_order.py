def winner(rows, now):
    if type(now) is not int or now < 0 or type(rows) is not list:
        raise ValueError

    seen = set()
    best_ticket = None
    best_priority = -1

    for row in rows:
        if type(row) is not tuple or len(row) != 3:
            raise ValueError

        ticket, priority, at = row
        if type(ticket) is not int or ticket <= 0 or ticket in seen:
            raise ValueError
        if type(priority) is not int or not 0 <= priority <= 2:
            raise ValueError
        if type(at) is not int or not 0 <= at <= now:
            raise ValueError

        seen.add(ticket)
        effective = min(2, priority + (now - at) // 60)
        if effective > best_priority or (
            effective == best_priority and ticket < best_ticket
        ):
            best_ticket = ticket
            best_priority = effective

    return best_ticket
