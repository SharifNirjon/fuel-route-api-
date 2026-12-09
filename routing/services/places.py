"""Look up a US place from "City, ST" text, using the imported Census places."""

from routing.models import Place
from routing.services.importing import make_name_key

FORMAT_HINT = 'Use the form "City, ST", for example "Chicago, IL"'


class InvalidLocation(ValueError):
    """The text is not in "City, ST" form."""


class PlaceNotFound(LookupError):
    """No imported place matches the city and state."""


def parse_location(text: str) -> tuple[str, str]:
    """Split "City, ST" into the city's matching key and the uppercase state."""
    # Split on the last comma, so a city name that contains a comma still works.
    city, comma, state = text.rpartition(",")
    name_key = make_name_key(city)
    state = state.strip().upper()
    if not comma or not name_key or len(state) != 2 or not state.isalpha():
        raise InvalidLocation(f'Could not read "{text.strip()}". {FORMAT_HINT}.')
    return name_key, state


def find_place(text: str) -> Place:
    """Return the Place for "City, ST" text."""
    name_key, state = parse_location(text)
    try:
        return Place.objects.get(name_key=name_key, state=state)
    except Place.DoesNotExist as error:
        raise PlaceNotFound(
            f'No US city "{text.strip()}" was found. '
            "Check the spelling, or try a nearby larger city."
        ) from error
