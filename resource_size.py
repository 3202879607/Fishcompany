def capacity(total, free):
    if type(total) is not int or type(free) is not int or total <= 0 or not 0 <= free <= total:
        raise ValueError("Invalid capacity")

    def gib(value):
        q, r = divmod(value * 10, 1 << 30)
        q += r > (1 << 29) or (r == (1 << 29) and q % 2)
        return f"{q // 10}.{q % 10}"

    return f"已用 {gib(total - free)} / {gib(total)} GiB · 可用 {gib(free)} GiB"
