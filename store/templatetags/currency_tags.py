from django import template
from decimal import Decimal, InvalidOperation

register = template.Library()


def format_indian_number(val_str):
    """
    Formats a numeric string according to the Indian numbering system.
    Examples:
        999 -> 999
        1499 -> 1,499
        10999 -> 10,999
        125000 -> 1,25,000
        1250000 -> 12,50,000
    """
    if not val_str:
        return '0'

    # Handle negative values
    is_negative = val_str.startswith('-')
    if is_negative:
        val_str = val_str[1:]

    # Separate integer and decimal components if present
    parts = val_str.split('.')
    int_str = parts[0]
    dec_str = parts[1] if len(parts) > 1 else ''

    # Strip leading zeros unless it's just '0'
    int_str = int_str.lstrip('0') or '0'

    # Apply Indian grouping: last 3 digits, then groups of 2 digits
    if len(int_str) <= 3:
        formatted_int = int_str
    else:
        last_three = int_str[-3:]
        remaining = int_str[:-3]
        groups = []
        while len(remaining) > 2:
            groups.append(remaining[-2:])
            remaining = remaining[:-2]
        if remaining:
            groups.append(remaining)
        groups.reverse()
        formatted_int = ",".join(groups) + "," + last_three

    result = f"{formatted_int}.{dec_str}" if dec_str else formatted_int
    return f"-{result}" if is_negative else result


def to_decimal(value):
    """Safely converts input to Decimal without floating-point precision loss."""
    if value is None or value == '':
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    try:
        cleaned = str(value).replace('$', '').replace('₹', '').replace(',', '').strip()
        return Decimal(cleaned)
    except (InvalidOperation, ValueError, TypeError):
        return None


@register.filter(name='inr')
def inr(value):
    """
    Django template filter to display prices in Indian currency (INR / ₹).
    Uses Indian numbering formatting:
        999 -> ₹999
        1499 -> ₹1,499
        12999 -> ₹12,999
        125000 -> ₹1,25,000
        1250000 -> ₹12,50,000
    Omits paise if .00, includes two decimal digits if non-zero paise exist.
    """
    if value is None or value == '':
        return '₹0'

    dec = to_decimal(value)
    if dec is None:
        return f"₹{value}"

    is_neg = dec < 0
    dec = abs(dec)

    # Check if there are non-zero paise
    paise = dec % 1
    if paise > 0:
        val_str = f"{dec:.2f}"
    else:
        val_str = f"{int(dec)}"

    formatted_num = format_indian_number(val_str)
    prefix = "-₹" if is_neg else "₹"
    return f"{prefix}{formatted_num}"


@register.filter(name='inr_num')
def inr_num(value):
    """
    Returns only the formatted number using Indian numbering system without the ₹ symbol.
    """
    if value is None or value == '':
        return '0'

    dec = to_decimal(value)
    if dec is None:
        return str(value)

    is_neg = dec < 0
    dec = abs(dec)

    paise = dec % 1
    if paise > 0:
        val_str = f"{dec:.2f}"
    else:
        val_str = f"{int(dec)}"

    formatted_num = format_indian_number(val_str)
    return f"-{formatted_num}" if is_neg else formatted_num
