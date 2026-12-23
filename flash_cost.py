from decimal import Decimal


def estimate(miss, hit, output, *, peak=False):
    for value in (miss, hit, output):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("token counts must be non-negative ints")
    if not isinstance(peak, bool):
        raise ValueError("peak must be bool")

    multiplier = 2 if peak else 1
    total = (
        Decimal(miss) * Decimal(1)
        + Decimal(hit) * Decimal("0.02")
        + Decimal(output) * Decimal(4)
    ) * multiplier
    return total / Decimal(1000000)
