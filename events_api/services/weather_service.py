import os
import random
import httpx
from typing import Dict, Any
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Severe weather conditions that trigger alerts
SEVERE_CONDITIONS = {"heavy_rain", "thunderstorm", "storm"}
VALID_CONDITIONS = ["clear", "cloudy", "rain", "heavy_rain", "thunderstorm", "storm"]


def get_weather(location: str) -> Dict[str, Any]:
    """
    Fetch weather information for a location.
    
    Uses real API if WEATHER_API_KEY is defined in environment.
    Otherwise, returns deterministic or simulated mock weather data.
    """
    api_key = os.getenv("WEATHER_API_KEY")

    # MODE 1: Real Weather API Integration (if API key is present)
    if api_key and api_key.strip():
        try:
            # Example integration with OpenWeatherMap API
            url = f"https://api.openweathermap.org/data/2.5/weather?q={location}&appid={api_key}&units=metric"
            response = httpx.get(url, timeout=5.0)
            if response.status_code == 200:
                data = response.json()
                weather_main = data.get("weather", [{}])[0].get("main", "").lower()
                temp = data.get("main", {}).get("temp", 25)

                # Map OpenWeatherMap conditions to standard system conditions
                condition = "clear"
                if "rain" in weather_main or "drizzle" in weather_main:
                    condition = "heavy_rain" if "heavy" in weather_main else "rain"
                elif "thunderstorm" in weather_main:
                    condition = "thunderstorm"
                elif "clouds" in weather_main:
                    condition = "cloudy"

                is_alert = condition in SEVERE_CONDITIONS
                return {
                    "location": location,
                    "condition": condition,
                    "temperature": round(temp),
                    "alert": is_alert,
                    "source": "live_api"
                }
        except Exception as e:
            print(f"Real Weather API failed ({e}). Falling back to simulation mode.")

    # MODE 2: Simulation / Fallback Mode (No API key required)
    loc_lower = location.lower()
    
    # Deterministic mapping for popular hackathon locations, fallback to pseudo-random
    if "goa" in loc_lower:
        condition = "heavy_rain"
        temp = 26
    elif "bengaluru" in loc_lower or "bangalore" in loc_lower:
        condition = "cloudy"
        temp = 24
    elif "mumbai" in loc_lower:
        condition = "rain"
        temp = 28
    elif "delhi" in loc_lower:
        condition = "clear"
        temp = 32
    else:
        condition = random.choice(VALID_CONDITIONS)
        temp = random.randint(20, 35)

    is_alert = condition in SEVERE_CONDITIONS

    return {
        "location": location,
        "condition": condition,
        "temperature": temp,
        "alert": is_alert,
        "source": "simulation"
    }
