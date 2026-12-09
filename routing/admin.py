"""Admin site registrations for browsing places and stations."""

from django.contrib import admin

from .models import Place, Station


@admin.register(Place)
class PlaceAdmin(admin.ModelAdmin):
    """Admin list for places, searchable by city name."""

    list_display = ["name", "state", "latitude", "longitude"]
    search_fields = ["name", "name_key"]


@admin.register(Station)
class StationAdmin(admin.ModelAdmin):
    """Admin list for stations, showing price and whether they are geocoded."""

    list_display = [
        "opis_id", "name", "city", "state", "price_per_gallon", "latitude", "longitude",
    ]
    search_fields = ["opis_id", "name", "city"]
