"""Bed limit rules for one flat. Plain code only: no AI model decides a limit.

Covers buildings for individuals, not families.
"""
from decimal import Decimal

GUIDE = "https://www.dm.gov.ae/documents/circular-1-3-1-1/"
RULES_VERSION = "2026-09-08"

# The numbers used by the calculation, each with where it came from.
RULES = {
    "bedrooms": {"value": 5, "text": "At least 5 m² of bedroom per person", "source": "Technical guide 4.1"},
    "kitchen": {"value": 1, "text": "At least 1 m² of kitchen per person", "source": "Technical guide 4.2"},
    "toilets": {"value": 4, "text": "One toilet for every 4 people", "source": "Technical guide 4.2"},
    "showers": {
        "value": 6,
        "full_bath_value": 4,
        "text": "A full bathroom serves 4 people, a separate shower serves 6",
        "source": "Technical guide 4.2",
    },
}


def _fits(area_m2, per_person) -> int:
    # Decimal(str()) keeps typed values such as 15.3 exact, so rounding down is safe.
    return int(Decimal(str(area_m2)) // Decimal(str(per_person)))


def room_places(area_m2) -> int:
    """People one sleeping room can hold, rounded down room by room."""
    return _fits(area_m2, RULES["bedrooms"]["value"])


def flat_capacity(bedrooms_m2, kitchen_m2, full_baths, toilets=0, showers=0):
    """Return (limit, every separate limit, names of the limits that decide it).

    `toilets` and `showers` are separate rooms, not those inside full bathrooms.
    """
    if kitchen_m2 <= 0:
        raise ValueError("A flat without its own kitchen is not supported yet")
    if any(a <= 0 for a in bedrooms_m2) or min(full_baths, toilets, showers) < 0:
        raise ValueError("Areas must be above zero and counts cannot be negative")
    bath = RULES["showers"]["full_bath_value"]
    limits = {
        "bedrooms": sum(room_places(a) for a in bedrooms_m2),
        "kitchen": _fits(kitchen_m2, RULES["kitchen"]["value"]),
        "toilets": RULES["toilets"]["value"] * (full_baths + toilets),
        "showers": bath * full_baths + RULES["showers"]["value"] * showers,
    }
    cap = min(limits.values())
    return cap, limits, [k for k, v in limits.items() if v == cap]
