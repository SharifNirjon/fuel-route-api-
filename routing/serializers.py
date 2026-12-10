"""Input validation for the route planning API."""

from rest_framework import serializers


class TripRequestSerializer(serializers.Serializer):
    """A trip request: start and finish as "City, ST" text."""

    start = serializers.CharField()
    finish = serializers.CharField()
