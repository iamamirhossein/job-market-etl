import re
from dataclasses import dataclass

# "$" is also used by CAD, AUD...; Remotive is US-centric, so we assume USD.
_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP"}
_CODES = ("USD", "EUR", "GBP", "CAD", "AUD", "CHF", "INR")

# A number like 85, 85.5, 85,5 (decimal comma), 85,000 or 85 000, then an optional k.
_AMOUNT_REGEX_PATTERN = re.compile(r"(\d+(?:[.,\s]\d+)*)\s*(k)?", re.IGNORECASE)

_PERIODS = {
    "hour": 2080,  # 40 hours x 52 weeks
    "hr": 2080,
    "day": 260,
    "week": 52,
    "w": 52,
    "month": 12,
    "m": 12,
    "year": 1,
    "yr": 1,
    "annum": 1,
}

_MIN_YEARLY, _MAX_YEARLY = 1_000, 2_000_000


@dataclass(frozen=True)
class Salary:
    min: float | None
    max: float | None
    currency: str | None


_EMPTY = Salary(min=None, max=None, currency=None)


def convert_to_number(raw: str, has_k: bool) -> float:
    parts = re.split(r"[.,\s]", raw)
    if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
        value = float("".join(parts))  # 85,000 or 85 000: thousands separators
    elif len(parts) == 2:
        value = float(f"{parts[0]}.{parts[1]}")  # 85.5 or 85,5: a decimal
    else:
        value = float(parts[0])
    return value * 1000 if has_k else value


def get_currency(text: str) -> str | None:
    upper = text.upper()
    for code in _CODES:
        if code in upper:
            return code
    for symbol, code in _SYMBOLS.items():
        if symbol in text:
            return code
    return None


def get_yearly_multiplier(text: str) -> int:
    lower = text.lower()
    for word, multiplier in _PERIODS.items():
        if re.search(rf"\b(per\s+|/\s*|an?\s+)?{word}", lower):
            return multiplier
    return 1


def parse_salary(text: str | None) -> Salary:
    """Best-effort parse of free-text salary into yearly min and max.

    Returns empty values when the text can't be read reliably: no salary is
    better than a wrong one.
    """
    if not text:
        return _EMPTY
    amounts = [
        convert_to_number(m[1], bool(m[2]))
        for m in _AMOUNT_REGEX_PATTERN.finditer(str(text))
    ]
    if not amounts or len(amounts) > 2:
        return _EMPTY

    multiplier = get_yearly_multiplier(text)
    low, high = min(amounts) * multiplier, max(amounts) * multiplier
    if not (_MIN_YEARLY <= low <= high <= _MAX_YEARLY):
        return _EMPTY
    return Salary(min=low, max=high, currency=get_currency(text))
