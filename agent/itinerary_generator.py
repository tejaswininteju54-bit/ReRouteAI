from typing import Dict, Any, List
from datetime import datetime, timedelta
from agent.models import TripPayload, DisruptionItemPayload, DisruptionAnalysis


def parse_iso_datetime(dt_str: str) -> datetime:
    """Safely parse ISO datetime string or return current time fallback."""
    try:
        return datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
    except Exception:
        return datetime.now()


def generate_original_itinerary(trip: TripPayload) -> Dict[str, Any]:
    """
    Generates a structured original itinerary object based on input trip parameters.
    """
    dep_dt = parse_iso_datetime(trip.departure_time)
    
    # Estimate original travel parameters based on mode
    if trip.travel_mode == "flight":
        duration_minutes = 120
        estimated_cost = min(5000.0, trip.budget * 0.5)
    elif trip.travel_mode == "bus":
        duration_minutes = 600
        estimated_cost = min(1500.0, trip.budget * 0.2)
    else:  # train
        duration_minutes = 720
        estimated_cost = min(1200.0, trip.budget * 0.15)

    arr_dt = dep_dt + timedelta(minutes=duration_minutes)

    return {
        "status": "original",
        "transport_mode": trip.travel_mode,
        "source": trip.source,
        "destination": trip.destination,
        "departure_time": dep_dt.isoformat(),
        "arrival_time": arr_dt.isoformat(),
        "estimated_duration_minutes": duration_minutes,
        "total_cost": estimated_cost,
        "segments": [
            {
                "segment_id": 1,
                "mode": trip.travel_mode,
                "from": trip.source,
                "to": trip.destination,
                "departure": dep_dt.isoformat(),
                "arrival": arr_dt.isoformat(),
                "cost": estimated_cost,
                "notes": f"Scheduled {trip.travel_mode.upper()} service from {trip.source} to {trip.destination}."
            }
        ]
    }


def generate_updated_itinerary(
    trip: TripPayload,
    disruptions: List[DisruptionItemPayload],
    analysis: DisruptionAnalysis
) -> Dict[str, Any]:
    """
    Generates a structured updated itinerary taking into account all active disruptions,
    budget constraints, travel preferences, and alternative transport options.
    """
    dep_dt = parse_iso_datetime(trip.departure_time)
    prefs = (trip.preferences or "").lower()

    # Determine highest disruption severity & details
    has_cancellation = any(d.event_type == "cancellation" for d in disruptions)
    max_delay = max([d.delay_minutes for d in disruptions] + [0])
    has_heavy_rain = any((d.weather_condition or "").lower() in ["heavy_rain", "thunderstorm", "storm"] for d in disruptions)
    has_traffic = any(d.event_type == "traffic_disruption" for d in disruptions)

    # Determine optimal alternative mode & cost
    if has_cancellation or (trip.travel_mode == "train" and (max_delay >= 120 or has_heavy_rain)):
        # Train service disrupted / heavy rain affecting tracks -> Switch to Express Bus or Flight if budget permits
        if ("flight" in prefs or "fastest" in prefs) and trip.budget >= 6000:
            alt_mode = "flight"
            duration_minutes = 150
            cost = min(5500.0, trip.budget * 0.7)
            notes = f"Rerouted to Direct Flight due to severe train disruption ({max_delay} min delay/weather)."
        else:
            alt_mode = "bus"
            duration_minutes = 660
            cost = min(2200.0, trip.budget * 0.4)
            notes = f"Rerouted to AC Express Sleeper Bus to bypass rain/rail delay."
        new_dep_dt = dep_dt + timedelta(minutes=45)

    elif trip.travel_mode == "bus" and (max_delay > 30 or has_traffic):
        # Bus affected by traffic/delay -> Shift departure or switch to Train
        if trip.budget >= 3000:
            alt_mode = "train"
            duration_minutes = 540
            cost = min(1800.0, trip.budget * 0.3)
            notes = f"Rerouted to Express Train to avoid road traffic congestion."
        else:
            alt_mode = "bus"
            duration_minutes = 600 + max_delay
            cost = min(1500.0, trip.budget * 0.2)
            notes = f"Adjusted bus departure schedule to account for road traffic."
        new_dep_dt = dep_dt + timedelta(minutes=30)

    else:
        # Flight or general delay -> Reschedule departure
        alt_mode = trip.travel_mode
        duration_minutes = 300 + max_delay
        cost = min(3000.0, trip.budget * 0.3)
        new_dep_dt = dep_dt + timedelta(minutes=max_delay if max_delay > 0 else 60)
        notes = f"Rescheduled {trip.travel_mode.upper()} departure to bypass disruption."

    # Ensure total cost does not exceed budget constraint
    if cost > trip.budget:
        cost = trip.budget * 0.85
        alt_mode = "bus"

    arr_dt = new_dep_dt + timedelta(minutes=duration_minutes)

    # Formulate human-readable reason
    reasons = []
    if max_delay > 0:
        reasons.append(f"delayed by {max_delay} minutes")
    if has_heavy_rain:
        reasons.append("heavy rain was detected")
    if has_traffic:
        reasons.append("heavy traffic was reported")
    if has_cancellation:
        reasons.append("service was cancelled")

    reason_text = "Replanning was triggered because " + (" and ".join(reasons) if reasons else "disruptions occurred") + "."

    return {
        "status": "replanned",
        "reason": reason_text,
        "transport_mode": alt_mode,
        "source": trip.source,
        "destination": trip.destination,
        "departure_time": new_dep_dt.isoformat(),
        "arrival_time": arr_dt.isoformat(),
        "estimated_duration_minutes": duration_minutes,
        "total_cost": cost,
        "is_simulated_data": True,
        "segments": [
            {
                "segment_id": 1,
                "mode": alt_mode,
                "from": trip.source,
                "to": trip.destination,
                "departure": new_dep_dt.isoformat(),
                "arrival": arr_dt.isoformat(),
                "cost": cost,
                "notes": notes
            }
        ]
    }
