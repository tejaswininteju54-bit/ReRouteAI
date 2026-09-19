from fastapi import APIRouter, HTTPException
from typing import List, Optional
from models.disruption import DisruptionEvent, DisruptionSimulationRequest
from models.trip import Trip
from services.travel_simulator import simulate_disruption
from services.event_service import (
    create_event,
    get_all_events,
    get_event_by_trip_id,
    send_event_to_ai,
    send_events_to_ai
)
from services.notification_service import evaluate_proactive_risks

router = APIRouter(tags=["Disruption & Events"])


@router.post("/simulate-disruption", summary="Simulate and trigger a travel disruption event")
def trigger_simulated_disruption(request: DisruptionSimulationRequest):
    """
    Simulates a travel disruption (delay, cancellation, weather, traffic),
    creates a structured DisruptionEvent, stores it, and dispatches it to the AI Agent.
    """
    try:
        # Construct Trip model from simulation request (using provided values or sensible defaults)
        trip = Trip(
            trip_id=request.trip_id,
            source=request.source,
            destination=request.destination,
            travel_mode=request.travel_mode,
            departure_time=request.departure_time or "2026-09-20T08:00:00",
            budget=request.budget if request.budget is not None else 15000.0,
            preferences=request.preferences or "fastest route"
        )

        # Generate disruption event
        event = simulate_disruption(
            trip=trip,
            disruption_type=request.disruption_type,
            delay_minutes=request.delay_minutes,
            weather_condition=request.weather_condition
        )

        # Save event in memory
        stored_event = create_event(event)

        # Evaluate proactive risks and store early warning push/in-app notifications
        try:
            evaluate_proactive_risks(trip.model_dump())
        except Exception as ne:
            print(f"[INFO] Proactive risk evaluation notice: {ne}")

        # Dispatch single event status to AI Agent
        ai_status = send_event_to_ai(stored_event)

        return {
            "success": True,
            "disruption_detected": True,
            "event": stored_event.model_dump(),
            "ai_status": ai_status
        }
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error simulating disruption: {str(e)}")


@router.get("/events", response_model=List[DisruptionEvent], summary="Get all stored disruption events")
def list_events():
    """
    Retrieve all recorded travel disruption events stored in memory.
    """
    return get_all_events()


@router.get("/events/{trip_id}", response_model=List[DisruptionEvent], summary="Get events by Trip ID")
def list_events_by_trip(trip_id: str):
    """
    Retrieve all disruption events associated with a specific trip_id.
    """
    events = get_event_by_trip_id(trip_id)
    if not events:
        # Return empty list rather than error, for clean frontend/AI consumption
        return []
    return events


@router.post("/events/{trip_id}/dispatch", summary="Collect and dispatch all trip disruptions to AI Agent")
def dispatch_trip_events_to_ai(trip_id: str):
    """
    Collects all recorded disruption events for the specified trip_id, combines them into
    a single structured payload, and dispatches to the AI Agent.
    """
    events = get_event_by_trip_id(trip_id)
    if not events:
        raise HTTPException(
            status_code=404,
            detail=f"No disruption events found for trip '{trip_id}'."
        )

    ai_status = send_events_to_ai(trip_id)

    return {
        "success": True,
        "trip_id": trip_id,
        "event_count": len(events),
        "disruptions": [e.model_dump() for e in events],
        "ai_status": ai_status
    }

