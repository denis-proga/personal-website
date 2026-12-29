"""Provinces served in person and conservative reserves for unknown trips.

All values are final minutes for one direction and already include the
15-minute buffer. They are used only when a route could not be calculated.
"""
import re

from .location_search import PROVINCES, canonical_province, normalized

HOME_PROVINCE = 'barcelona'
FAR_PROVINCES = frozenset(('girona', 'tarragona', 'lleida'))
SERVED = FAR_PROVINCES | {HOME_PROVINCE}
KNOWN = frozenset(normalized(name) for group in PROVINCES.split('|') for name in group.split('/'))
SAME_CITY = 45
OTHER_CITY = 90
FAR = 180


def province_problem(value):
    """Validation code for an in-person address, or an empty string."""
    if normalized(value) not in KNOWN:
        return 'provinceUnknown'
    return '' if canonical_province(value) in SERVED else 'provinceNotServed'


def cities(address):
    """Possible city names in an owner's free-text address."""
    return {re.sub(r'^\d{5}\s+', '', normalized(part)) for part in address.split(',') if part.strip()}


def same_city(first, second):
    for one, other in ((first, second), (second, first)):
        if one.city and normalized(one.city) in (cities(other.address) | {normalized(other.city)}):
            return True
    return False


def default_reserve(first, second):
    provinces = {canonical_province(place.province) for place in (first, second) if place.province}
    # Anything outside Barcelona, including visits saved before this rule.
    if provinces - {HOME_PROVINCE}:
        return FAR
    return SAME_CITY if same_city(first, second) else OTHER_CITY
