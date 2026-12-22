from utils.openweather_client import openweather_get_json


def get_coordinates(location):
    data = openweather_get_json(
        "https://api.openweathermap.org/geo/1.0/direct",
        {"q": location, "limit": 1},
    )

    if not data:
        raise ValueError("Location not found")

    return data[0]["lat"], data[0]["lon"]


def get_city_from_coordinates(lat, lon):
    """Reverse geocoding: Get city name from latitude and longitude"""
    data = openweather_get_json(
        "https://api.openweathermap.org/geo/1.0/reverse",
        {"lat": lat, "lon": lon, "limit": 1},
    )

    if not data:
        raise ValueError("Location not found for coordinates")

    return data[0].get("name", "Unknown")
