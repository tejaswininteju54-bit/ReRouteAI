from typing import Optional, List, Dict, Any
from fastapi import APIRouter, HTTPException, Query
from models.trip import Trip
from services.weather_service import get_weather
from services.maps_service import get_route_info
from services.travel_simulator import detect_disruption

router = APIRouter(tags=["Trip Monitoring"])


@router.get("/weather/{location}", summary="Check weather conditions at location")
def check_weather(location: str):
    """
    Get weather data for a given location.
    
    Uses real API if `WEATHER_API_KEY` is configured, else returns simulated weather.
    """
    if not location or not location.strip():
        raise HTTPException(status_code=400, detail="Location name must not be empty.")
    
    try:
        return get_weather(location.strip())
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error checking weather: {str(e)}")


@router.get("/route", summary="Get estimated route information")
def check_route(
    source: str = Query(..., description="Origin city/location", example="Bengaluru"),
    destination: str = Query(..., description="Destination city/location", example="Goa")
):
    """
    Get distance, duration, and traffic estimation for travel between source and destination.
    """
    if not source.strip() or not destination.strip():
        raise HTTPException(status_code=400, detail="Source and destination parameters are required.")
    
    try:
        return get_route_info(source.strip(), destination.strip())
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error checking route: {str(e)}")


@router.post("/monitor-trip", summary="Monitor live trip conditions")
def monitor_trip(trip: Trip):
    """
    Monitors weather and route conditions for an active trip, evaluating potential disruptions.
    """
    try:
        weather_info = get_weather(trip.destination)
        route_info = get_route_info(trip.source, trip.destination)

        # Detect potential disruptions based on monitoring
        detection = detect_disruption(
            weather_condition=weather_info.get("condition"),
            traffic_level=route_info.get("traffic_level")
        )

        return {
            "trip_id": trip.trip_id,
            "source": trip.source,
            "destination": trip.destination,
            "travel_mode": trip.travel_mode,
            "weather": weather_info,
            "route": route_info,
            "disruption_detected": detection.disruption_detected,
            "reason": detection.reason,
            "severity": detection.severity
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error monitoring trip: {str(e)}")


@router.post("/monitor-proactive/{trip_id}", summary="Check active trip for upcoming disruptions and generate proactive warnings")
def monitor_proactive_trip(trip_id: str, trip_data: Optional[dict] = None):
    """
    Evaluates upcoming disruptions (forecast weather, delays, cancellations, heavy traffic)
    for the specified trip_id and returns generated early warning notifications.
    """
    from database.sqlite_db import get_trip, get_notifications_for_trip
    from services.notification_service import evaluate_proactive_risks

    trip = None
    if trip_data and isinstance(trip_data, dict):
        trip = trip_data
    else:
        trip = get_trip(trip_id)

    if not trip:
        raise HTTPException(status_code=404, detail=f"Trip '{trip_id}' not found.")

    try:
        created_notifications = evaluate_proactive_risks(trip)
        all_notifications = get_notifications_for_trip(trip_id)

        status = "no_risk"
        if any(n.get("severity") == "critical" for n in all_notifications):
            status = "critical"
        elif any(n.get("severity") in ("high", "medium") for n in all_notifications):
            status = "warning"

        return {
            "trip_id": trip_id,
            "status": status,
            "notifications_created": len(created_notifications),
            "notifications": created_notifications,
            "all_notifications": all_notifications
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error evaluating proactive risks: {str(e)}")


@router.get("/notifications/{trip_id}", summary="Get proactive notifications for trip")
def get_trip_notifications(trip_id: str):
    """
    Retrieve all stored notifications for a given trip ID.
    """
    from database.sqlite_db import get_notifications_for_trip
    return get_notifications_for_trip(trip_id)


@router.post("/notifications/{notification_id}/read", summary="Mark notification as read")
def read_trip_notification(notification_id: str):
    """
    Mark a notification as read.
    """
    from database.sqlite_db import mark_notification_as_read
    success = mark_notification_as_read(notification_id)
    return {"success": success, "notification_id": notification_id}

