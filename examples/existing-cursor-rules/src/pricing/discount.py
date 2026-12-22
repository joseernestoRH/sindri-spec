from decimal import Decimal


def apply_discount(price: Decimal, percent: Decimal) -> Decimal:
    """Return the discounted price rounded to cents."""
    if price < 0 or not 0 <= percent <= 100:
        raise ValueError("price must be positive and percent between 0 and 100")
    return (price * (100 - percent) / 100).quantize(Decimal("0.01"))
