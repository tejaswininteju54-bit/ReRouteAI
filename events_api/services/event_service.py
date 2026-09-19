import os
import httpx
from typing import List, Dict, Any
from dotenv import load_dotenv
from models.disruption import DisruptionEvent

load_dotenv()

# In-memory storage for disruption events
events_db: List[DisruptionEvent] = []


def create_event(event: DisruptionEvent) -> DisruptionEvent:
    """
    Store a new disruption event in memory.
    """
    events_db.append(event)
    return event


def get_all_events() -> List[DisruptionEvent]:
    """
    Retrieve all stored disruption events.
    """
    return events_db


def get_event_by_trip_id(trip_id: str) -> List[DisruptionEvent]:
    """
    Retrieve all disruption events associated with a specific trip_id.
    """
    return [e for e in events_db if e.trip_id == trip_id]


def clear_events() -> None:
    """
    Clear all stored events (useful for resetting demo state).
    """
    global events_db
    events_db = []


def send_event_to_ai(event: DisruptionEvent) -> Dict[str, Any]:
    """
    Sends structured disruption event payload to the AI Agent.
    
    MODE 1: Sends HTTP POST request if AI_AGENT_URL environment variable is set.
    MODE 2: Returns mock ready-state response if AI Agent is unavailable or endpoint is unset.
    """
    ai_agent_url = os.getenv("AI_AGENT_URL")

    # Format payload strictly adhering to the API contract
    mode = str(event.travel_mode or "train").lower()
    if mode not in ["train", "bus", "flight"]:
        mode = "train"

    contract_payload = {
        "event_id": event.event_id,
        "trip": {
            "trip_id": event.trip_id,
            "source": event.source,
            "destination": event.destination,
            "travel_mode": mode,
            "departure_time": event.departure_time,
            "budget": event.budget,
            "preferences": event.preferences
        },
        "disruption": {
            "event_type": event.event_type,
            "severity": event.severity,
            "description": event.description,
            "delay_minutes": event.delay_minutes,
            "weather_condition": event.weather_condition
        },
        "timestamp": event.timestamp
    }

    # MODE 1: Try sending to real AI Agent URL if configured
    if ai_agent_url and ai_agent_url.strip():
        try:
            response = httpx.post(ai_agent_url.strip(), json=contract_payload, timeout=5.0)
            if response.status_code in [200, 201]:
                return {
                    "status": "sent_to_ai",
                    "mode": "live",
                    "ai_response": response.json()
                }
            else:
                return {
                    "status": "ai_agent_error",
                    "mode": "live",
                    "message": f"AI Agent responded with status code {response.status_code}",
                    "details": response.text,
                    "event_payload": contract_payload
                }
        except httpx.RequestError as exc:
            print(f"Could not connect to AI Agent at {ai_agent_url}: {exc}")
            # Fall through to MODE 2 gracefully

    # MODE 2: Standalone Mock Mode (AI Agent offline/not yet connected)
    return {
        "status": "event_ready_for_ai",
        "mode": "simulated",
        "message": "Disruption event successfully generated and ready for AI analysis.",
        "contract_payload": contract_payload
    }


def send_events_to_ai(trip_id: str) -> Dict[str, Any]:
    """
    Collects all recorded disruption events for a specific trip, combines them into
    a single structured payload, and dispatches to the AI Agent.
    
    1. Retrieves all events for trip_id.
    2. Builds a combined JSON payload with trip metadata and multiple disruption events.
    3. Sends HTTP POST to AI_AGENT_URL if configured.
    4. Returns simulated fallback response if AI Agent is unavailable/unconfigured.
    """
    events = get_event_by_trip_id(trip_id)
    if not events:
        return {
            "status": "no_events_found",
            "message": f"No disruption events found for trip {trip_id}",
            "combined_payload": None
        }

    first_event = events[0]
    trip_mode = str(first_event.travel_mode or "train").lower()
    if trip_mode not in ["train", "bus", "flight"]:
        trip_mode = "train"

    combined_payload = {
        "trip": {
            "trip_id": trip_id,
            "source": first_event.source,
            "destination": first_event.destination,
            "travel_mode": trip_mode,
            "departure_time": first_event.departure_time,
            "budget": first_event.budget,
            "preferences": first_event.preferences
        },
        "disruptions": [
            {
                "event_id": e.event_id,
                "event_type": e.event_type,
                "severity": e.severity,
                "description": e.description,
                "delay_minutes": e.delay_minutes,
                "weather_condition": e.weather_condition,
                "timestamp": e.timestamp
            }
            for e in events
        ]
    }


    ai_agent_url = os.getenv("AI_AGENT_URL")

    if ai_agent_url and ai_agent_url.strip():
        try:
            response = httpx.post(ai_agent_url.strip(), json=combined_payload, timeout=5.0)
            if response.status_code in [200, 201]:
                return {
                    "status": "sent_to_ai",
                    "mode": "live",
                    "ai_response": response.json()
                }
            else:
                return {
                    "status": "ai_agent_error",
                    "mode": "live",
                    "message": f"AI Agent responded with status code {response.status_code}",
                    "details": response.text,
                    "combined_payload": combined_payload
                }
        except Exception as exc:
            print(f"Could not connect to AI Agent at {ai_agent_url}: {exc}")

    return {
        "status": "event_ready_for_ai",
        "mode": "simulated",
        "message": f"Combined {len(events)} disruption event(s) for trip {trip_id}. Payload ready for AI processing.",
        "combined_payload": combined_payload
    }

