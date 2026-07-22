from rest_framework import serializers


class LocationField(serializers.Field):
    """
    Accepts either:
      - a free-text place name/address string, e.g. "Chicago, IL"
      - a {"lat": 41.8, "lon": -87.6} object

    Normalizes to a dict: {"text": str|None, "lat": float|None, "lon": float|None}
    """

    def to_internal_value(self, data):
        if isinstance(data, str):
            if not data.strip():
                raise serializers.ValidationError("Location string cannot be empty.")
            return {"text": data.strip(), "lat": None, "lon": None}
        if isinstance(data, dict):
            lat, lon = data.get("lat"), data.get("lon")
            if lat is None or lon is None:
                raise serializers.ValidationError("Location object must include 'lat' and 'lon'.")
            try:
                return {"text": None, "lat": float(lat), "lon": float(lon)}
            except (TypeError, ValueError):
                raise serializers.ValidationError("'lat' and 'lon' must be numbers.")
        raise serializers.ValidationError(
            "Location must be a string (e.g. 'Chicago, IL') or an object with lat/lon."
        )

    def to_representation(self, value):
        return value


class RouteRequestSerializer(serializers.Serializer):
    start = LocationField()
    finish = LocationField()
