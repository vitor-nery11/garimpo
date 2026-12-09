import re


def normalize_brazil_phone(raw_phone: str | None) -> str:
    """Normalize Brazilian phone numbers to digits-only format starting with 55."""
    if not raw_phone:
        return ''
    digits = re.sub(r'\D+', '', raw_phone)
    if not digits:
        return ''
    if digits.startswith('0'):
        digits = digits[1:]
    if not digits.startswith('55') and len(digits) in (10, 11):
        digits = f'55{digits}'
    return digits


def brazil_phone_variants(raw_phone: str | None) -> list[str]:
    """Return both 12-digit and 13-digit Brazilian WhatsApp variants (with/without 9th digit)."""
    clean = normalize_brazil_phone(raw_phone)
    if not clean:
        return []
    variants = [clean]
    if clean.startswith('55'):
        ddd = clean[2:4]
        subscriber = clean[4:]
        if len(subscriber) == 9 and subscriber.startswith('9'):
            without_nine = f'55{ddd}{subscriber[1:]}'
            if without_nine not in variants:
                variants.append(without_nine)
        elif len(subscriber) == 8:
            with_nine = f'55{ddd}9{subscriber}'
            if with_nine not in variants:
                variants.append(with_nine)
    return variants


def is_brazil_mobile_phone(raw_phone: str | None) -> bool:
    """Return True for Brazilian mobile numbers (55 + 2-digit DDD + 9 + 8 digits)."""
    clean = normalize_brazil_phone(raw_phone)
    return len(clean) == 13 and clean.startswith('55') and clean[4] == '9'
