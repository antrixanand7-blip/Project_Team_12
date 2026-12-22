from utils.openweather_client import openweather_get_json


def get_weather(lat, lon):
    data = openweather_get_json(
        "https://api.openweathermap.org/data/2.5/weather",
        {"lat": lat, "lon": lon, "units": "metric"},
    )

    if "main" not in data:
        raise ValueError("Weather API failed")

    return {
        "temperature": data["main"]["temp"],
        "humidity": data["main"]["humidity"],
        "condition": data["weather"][0]["main"],
    }
