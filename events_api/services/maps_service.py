import os
import httpx
from typing import Dict, Any
from dotenv import load_dotenv

load_dotenv()

# Pre-calculated route database for common routes (Bengaluru <-> Goa, etc.)
KNOWN_ROUTES = {
    ("bengaluru", "goa"): {
        "estimated_distance_km": 560,
        "estimated_duration_minutes": 600,
        "traffic_level": "medium",
    },
    ("mumbai", "goa"): {
        "estimated_distance_km": 590,
        "estimated_duration_minutes": 630,
        "traffic_level": "low",
    },
    ("delhi", "jaipur"): {
        "estimated_distance_km": 280,
        "estimated_duration_minutes": 300,
        "traffic_level": "high",
    }
}


def get_route_info(source: str, destination: str) -> Dict[str, Any]:
    """
    Fetch route and travel duration estimations between source and destination.
    
    Supports real Maps API integration if MAPS_API_KEY is configured,
    otherwise uses simulated/hackathon mock data.
    """
    api_key = os.getenv("MAPS_API_KEY")

    # MODE 1: Real Maps API Integration (Placeholder for Google Maps / Distance Matrix API)
    if api_key and api_key.strip():
        try:
            url = f"https://maps.googleapis.com/maps/api/distancematrix/json?origins={source}&destinations={destination}&key={api_key}"
            response = httpx.get(url, timeout=5.0)
            if response.status_code == 200:
                data = response.json()
                element = data["rows"][0]["elements"][0]
                distance_km = element["distance"]["value"] / 1000.0
                duration_min = int(element["duration"]["value"] / 60)
                return {
                    "source": source,
                    "destination": destination,
                    "estimated_distance_km": round(distance_km, 1),
                    "estimated_duration_minutes": duration_min,
                    "traffic_level": "medium",
                    "source_type": "live_api"
                }
        except Exception as e:
            print(f"Maps API call failed ({e}). Falling back to simulation mode.")

    # MODE 2: Simulation Mode
    s_clean = source.strip().lower()
    d_clean = destination.strip().lower()

    # Look up known route or estimate dynamically
    route_key = (s_clean, d_clean)
    reverse_key = (d_clean, s_clean)

    if route_key in KNOWN_ROUTES:
        info = KNOWN_ROUTES[route_key]
    elif reverse_key in KNOWN_ROUTES:
        info = KNOWN_ROUTES[reverse_key]
    else:
        # Default mock estimate based on string length hashing for consistency
        dist = 300 + (abs(hash(source + destination)) % 400)
        info = {
            "estimated_distance_km": dist,
            "estimated_duration_minutes": int(dist * 1.1),
            "traffic_level": "medium"
        }

    return {
        "source": source,
        "destination": destination,
        "estimated_distance_km": info["estimated_distance_km"],
        "estimated_duration_minutes": info["estimated_duration_minutes"],
        "traffic_level": info["traffic_level"],
        "source_type": "simulation"
    }
