import uuid
import datetime
import random
from typing import Optional, Dict, Any
from models.trip import Trip
from models.disruption import DisruptionEvent, DisruptionDetectionResult

# Predefined weather conditions trigger set
SEVERE_WEATHER_SET = {"heavy_rain", "thunderstorm", "storm"}


SEVERITY_LEVELS = {"low": 0, "medium": 1, "high": 2, "critical": 3}
SEVERITY_NAMES = {0: "low", 1: "medium", 2: "high", 3: "critical"}


def detect_disruption(
    weather_condition: Optional[str] = None,
    delay_minutes: int = 0,
    is_cancelled: bool = False,
    traffic_level: Optional[str] = None
) -> DisruptionDetectionResult:
    """
    Evaluates trip parameters to determine if a travel disruption has occurred.
    
    Detection Rules:
    1. Weather condition is heavy_rain, thunderstorm, or storm.
    2. Travel delay exceeds 30 minutes.
    3. Trip/transport service is cancelled.
    4. Road traffic level is 'high'.
    
    If multiple conditions occur simultaneously, the highest severity is retained.
    """
    reasons = []
    max_severity_rank = 0  # 0: low, 1: medium, 2: high, 3: critical

    if is_cancelled:
        reasons.append("Transport service has been cancelled.")
        max_severity_rank = max(max_severity_rank, SEVERITY_LEVELS["critical"])

    if weather_condition and weather_condition.lower() in SEVERE_WEATHER_SET:
        reasons.append(f"Severe weather alert: {weather_condition} detected.")
        max_severity_rank = max(max_severity_rank, SEVERITY_LEVELS["high"])

    if delay_minutes > 30:
        reasons.append(f"Travel delay of {delay_minutes} minutes detected (>30 min threshold).")
        sev = "high" if delay_minutes >= 120 else "medium"
        max_severity_rank = max(max_severity_rank, SEVERITY_LEVELS[sev])

    if traffic_level and traffic_level.lower() == "high":
        reasons.append("High traffic level reported along the route.")
        max_severity_rank = max(max_severity_rank, SEVERITY_LEVELS["medium"])

    is_detected = len(reasons) > 0

    if not is_detected:
        return DisruptionDetectionResult(
            disruption_detected=False,
            reason="Normal travel conditions. No disruptions detected.",
            severity="low"
        )

    return DisruptionDetectionResult(
        disruption_detected=True,
        reason=" | ".join(reasons),
        severity=SEVERITY_NAMES[max_severity_rank]
    )


def simulate_disruption(
    trip: Trip,
    disruption_type: Optional[str] = None,
    delay_minutes: Optional[int] = None,
    weather_condition: Optional[str] = None
) -> DisruptionEvent:
    """
    Simulates realistic travel disruptions for a given trip.
    
    Supports explicit manual inputs for reliable hackathon testing,
    or random generation if parameters are omitted.
    """
    mode = trip.travel_mode.lower()
    
    # If no disruption_type specified, choose randomly among supported types
    if not disruption_type:
        possible_types = ["delay", "cancellation", "weather_alert", "traffic_disruption"]
        disruption_type = random.choice(possible_types)

    dt_type = disruption_type.lower()
    
    # Determine delay minutes
    final_delay = 0
    if delay_minutes is not None:
        final_delay = delay_minutes
    elif dt_type == "delay":
        final_delay = 120  # Default 2-hour delay for hackathon demo
    elif dt_type == "traffic_disruption":
        final_delay = 60
    elif dt_type == "weather_alert":
        final_delay = 90

    # Determine weather condition
    final_weather = weather_condition
    if dt_type == "weather_alert" and not final_weather:
        final_weather = "heavy_rain"

    # Determine cancellation flag
    is_cancelled = (dt_type == "cancellation")

    # Evaluate detection logic to get official severity & reason
    detection = detect_disruption(
        weather_condition=final_weather,
        delay_minutes=final_delay,
        is_cancelled=is_cancelled,
        traffic_level="high" if dt_type == "traffic_disruption" else None
    )

    # Generate user-friendly description based on mode and disruption type
    if dt_type == "cancellation":
        description = f"{mode.capitalize()} from {trip.source} to {trip.destination} has been CANCELLED."
    elif dt_type == "delay":
        reason_suffix = f" due to {final_weather}." if final_weather else "."
        description = f"{mode.capitalize()} delayed by {final_delay} minutes{reason_suffix}"
    elif dt_type == "weather_alert":
        description = f"Severe weather alert ({final_weather}) issued for route from {trip.source} to {trip.destination}."
    elif dt_type == "traffic_disruption":
        description = f"Heavy traffic congestion reported between {trip.source} and {trip.destination}, causing {final_delay} min delay."
    else:
        description = f"Unexpected disruption detected during {mode} trip from {trip.source} to {trip.destination}."

    # UUID-based event ID (EVT-xxxxxxxx)
    event_id = f"EVT-{uuid.uuid4().hex[:8]}"
    timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()

    return DisruptionEvent(
        event_id=event_id,
        trip_id=trip.trip_id,
        event_type=dt_type,
        severity=detection.severity,
        description=description,
        source=trip.source,
        destination=trip.destination,
        travel_mode=trip.travel_mode,
        departure_time=trip.departure_time,
        budget=trip.budget,
        preferences=trip.preferences,
        delay_minutes=final_delay,
        weather_condition=final_weather,
        timestamp=timestamp
    )


