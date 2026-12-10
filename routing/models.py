"""Database models for US places and fuel stations."""

from django.db import models


class Place(models.Model):
    """A US city with coordinates, used to geocode "City, ST" input offline."""

    name = models.CharField(max_length=120)
    # Lowercase, trimmed copy of name so lookups ignore case and stray spaces.
    name_key = models.CharField(max_length=120)
    state = models.CharField(max_length=2)
    latitude = models.FloatField()
    longitude = models.FloatField()

    class Meta:
        """Sort places by state, then name; one place per name key and state."""

        ordering = ["state", "name"]
        # The unique constraint also gives the (name_key, state) lookup an index.
        constraints = [
            models.UniqueConstraint(
                fields=["name_key", "state"], name="unique_place_name_state"
            ),
        ]

    def __str__(self) -> str:
        """Return the place as "City, ST"."""
        return f"{self.name}, {self.state}"


class Station(models.Model):
    """A fuel station from the OPIS price list, one row per OPIS Truckstop ID."""

    opis_id = models.IntegerField(unique=True)
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=120)
    state = models.CharField(max_length=2)
    price_per_gallon = models.DecimalField(max_digits=6, decimal_places=3)
    # Empty until the station's city is matched to a Place.
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)

    class Meta:
        """Sort stations by state, city and name; index state for route searches."""

        ordering = ["state", "city", "name"]
        indexes = [models.Index(fields=["state"])]

    def __str__(self) -> str:
        """Return the station name with its city and state."""
        return f"{self.name} ({self.city}, {self.state})"
