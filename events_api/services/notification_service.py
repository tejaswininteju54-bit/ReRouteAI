import os
import json
import uuid
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta

from database.sqlite_db import (
    get_trip,
    save_trip,
    get_disruptions_for_trip,
    save_notification,
    get_notifications_for_trip,
    update_notification_status
)
from services.weather_service import get_weather
from services.maps_service import get_route_info

# ----------------------------------------------------------------------
# WEB PUSH PROVIDER IMPLEMENTATION (Server-Side Web Push via pywebpush)
# ----------------------------------------------------------------------
def send_push_notification(
    title: str,
    message: str,
    subscription_info: Optional[Dict[str, Any]] = None,
    data: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Sends a server-side Web Push notification using pywebpush if VAPID keys
    and client subscription info are configured.
    Gracefully falls back to in-app notification center when credentials/subscription are absent.
    """
    vapid_private_key = os.getenv("VAPID_PRIVATE_KEY")
    vapid_public_key = os.getenv("VAPID_PUBLIC_KEY")
    vapid_email = os.getenv("VAPID_CLAIM_EMAIL", "mailto:notifications@rerouteai.com")

    if not vapid_private_key or not vapid_public_key or not subscription_info:
        print("[INFO] Web Push credentials/subscription missing. Operating in-app notification fallback.")
        return {
            "delivered": False,
            "provider": "in_app_fallback",
            "message": "Push notification stored in In-App Notification Center."
        }

    try:
        from pywebpush import webpush, WebPushException

        payload = json.dumps({
            "title": title,
            "body": message,
            "data": data or {}
        })

        webpush(
            subscription_info=subscription_info,
            data=payload,
            vapid_private_key=vapid_private_key,
            vapid_claims={"sub": vapid_email},
            ttl=86400
        )
        return {
            "delivered": True,
            "provider": "pywebpush",
            "message": "Web Push notification successfully dispatched to client browser."
        }
    except Exception as e:
        print(f"[WARN] Web Push dispatch failed: {e}. Falling back to in-app notification.")
        return {
            "delivered": False,
            "provider": "in_app_fallback",
            "error": str(e),
            "message": "Failed to dispatch Web Push; in-app notification active."
        }


# ----------------------------------------------------------------------
# PROACTIVE RISK EVALUATOR & EARLY WARNING LOGIC
# ----------------------------------------------------------------------
def evaluate_proactive_risks(
    trip_or_id: Any,
    subscription_info: Optional[Dict[str, Any]] = None,
    forecast_weather: Optional[str] = None,
    predicted_delay: Optional[int] = None,
    simulated_traffic: Optional[str] = None,
    lead_time_minutes: int = 45,
    db_path: Optional[str] = None
) -> List[Dict[str, Any]]:
    """
    Evaluates upcoming risks for an active trip before disruptions affect the journey.
    Analyzes weather alerts, predicted delays, service cancellations, and traffic congestion.
    Uses unique deduplication keys to prevent repeated notifications across page refreshes.
    Returns list of newly created notification dicts.
    """
    from database.sqlite_db import DB_PATH as DEFAULT_DB_PATH
    actual_db_path = db_path or DEFAULT_DB_PATH

    if isinstance(trip_or_id, dict):
        trip = trip_or_id
        trip_id = str(trip.get("trip_id") or "TRIP_USER").strip()
    elif isinstance(trip_or_id, str) and trip_or_id.strip():
        trip_id = trip_or_id.strip()
        trip = get_trip(trip_id, db_path=actual_db_path)
    else:
        return []

    if not trip or not trip_id:
        return []

    # Ensure active trip is persisted in SQLite DB
    try:
        save_trip(trip, db_path=actual_db_path)
    except Exception as e:
        print(f"[INFO] Active trip auto-save notice: {e}")

    src = trip.get("source", "Origin")
    dst = trip.get("destination", "Destination")
    mode = str(trip.get("travel_mode", "train")).lower()
    mode_title = mode.title()
    dep_raw = str(trip.get("departure_time", ""))

    disruptions = get_disruptions_for_trip(trip_id, db_path=actual_db_path)
    created_notifications = []

    # Process explicit test overrides if provided
    eval_weather = forecast_weather
    eval_delay = predicted_delay
    eval_traffic = simulated_traffic

    # 1. EVALUATE WEATHER ALERTS & FORECAST WARNINGS
    weather_conditions_to_check = []
    if eval_weather:
        weather_conditions_to_check.append(eval_weather)
    
    for d in disruptions:
        w = str(d.get("weather_condition") or "").lower()
        if w and w not in ["none", "clear", "cloudy"] and w not in weather_conditions_to_check:
            weather_conditions_to_check.append(w)
        if str(d.get("event_type") or "").lower() == "weather_alert" and not w:
            if "weather_alert" not in weather_conditions_to_check:
                weather_conditions_to_check.append("weather_alert")

    for w_cond in weather_conditions_to_check:
        w_clean = w_cond.lower()
        if w_clean in ["heavy_rain", "thunderstorm", "storm", "rain", "weather_alert"]:
            if w_clean in ["thunderstorm", "storm"]:
                sev = "high"
                title = f"⚡ Severe {w_clean.replace('_', ' ').title()} Warning Expected"
                msg = f"Forecast warning — severe {w_clean} expected near {dst} along route from {src} in {lead_time_minutes} minutes. High risk of route impairment."
                lt = lead_time_minutes
            elif w_clean == "heavy_rain":
                sev = "high"
                title = "🌧️ Heavy Rain Expected"
                msg = f"Forecast warning — heavy rain expected near {dst} along route from {src} in {lead_time_minutes} minutes. Possible travel delay."
                lt = lead_time_minutes
            elif w_clean == "rain":
                sev = "info"
                title = "🌦️ Rain Advisory Expected"
                msg = f"Forecast warning — rain expected near {dst} along route from {src} in {lead_time_minutes} minutes. Low-to-moderate schedule impact."
                lt = lead_time_minutes
            else:
                sev = "medium"
                title = "⚡ Weather Alert Expected"
                msg = f"Forecast warning — weather alert reported along route from {src} to {dst}."
                lt = lead_time_minutes

            now_dt = datetime.now()
            issued_at = now_dt.isoformat()
            expected_impact = (now_dt + timedelta(minutes=lt)).isoformat()

            dedup_key = f"{trip_id}:weather:{w_clean}"

            n_data = {
                "notification_id": f"NOTIF-WX-{uuid.uuid4().hex[:8]}",
                "trip_id": trip_id,
                "event_type": "weather_alert",
                "severity": sev,
                "title": title,
                "message": msg,
                "status": "WARNING_SENT",
                "lead_time_minutes": lt,
                "expected_time": expected_impact,
                "created_at": issued_at,
                "read": False,
                "deduplication_key": dedup_key
            }

            title_clean = title.encode('ascii', 'ignore').decode('ascii')
            print(f"[NOTIFICATION] Creating notification for trip: {trip_id} - {title_clean}")
            saved = save_notification(n_data, db_path=actual_db_path)
            if saved:
                created_notifications.append(saved)
                send_push_notification(title, msg, subscription_info, {"trip_id": trip_id, "action": "view_weather"})

    # 2. EVALUATE PREDICTED DELAYS
    delays_to_check = []
    if eval_delay is not None and eval_delay > 0:
        delays_to_check.append(eval_delay)
    
    for d in disruptions:
        dm = int(d.get("delay_minutes", 0) or 0)
        if dm > 0 and dm not in delays_to_check:
            delays_to_check.append(dm)

    for delay in delays_to_check:
        if delay >= 120:
            sev = "high"
            title = f"🚨 Major {mode_title} Delay Expected"
            msg = f"Your scheduled {mode_title} journey ({src} ➔ {dst}) is predicted to be delayed by {delay} minutes. Alternative travel options are being evaluated."
            status = "WARNING_SENT"
        elif delay > 30:
            sev = "medium"
            title = f"⚠️ Possible {mode_title} Delay"
            msg = f"Your scheduled {mode_title} journey ({src} ➔ {dst}) may be delayed by {delay} minutes. ReRouteAI is monitoring the situation."
            status = "WARNING_SENT"
        else:
            sev = "info"
            title = f"⏱️ Minor {mode_title} Schedule Shift"
            msg = f"Minor schedule shift of {delay} minutes recorded for {mode_title} service from {src} to {dst}."
            status = "PREDICTED"

        now_dt = datetime.now()
        issued_at = now_dt.isoformat()
        lt = 30
        expected_impact = (now_dt + timedelta(minutes=lt)).isoformat()
        if dep_raw and ("T" in dep_raw or "-" in dep_raw):
            try:
                expected_impact = datetime.fromisoformat(dep_raw).isoformat()
            except Exception:
                pass

        dedup_key = f"{trip_id}:delay:{delay}"

        n_data = {
            "notification_id": f"NOTIF-DLY-{uuid.uuid4().hex[:8]}",
            "trip_id": trip_id,
            "event_type": "delay",
            "severity": sev,
            "title": title,
            "message": msg,
            "status": status,
            "lead_time_minutes": lt,
            "expected_time": expected_impact,
            "created_at": issued_at,
            "read": False,
            "deduplication_key": dedup_key
        }

        saved = save_notification(n_data, db_path=actual_db_path)
        if saved:
            created_notifications.append(saved)
            send_push_notification(title, msg, subscription_info, {"trip_id": trip_id, "action": "find_alternatives"})

    # 3. EVALUATE SERVICE CANCELLATIONS
    for d in disruptions:
        ev_type = str(d.get("event_type") or "").lower()
        if ev_type == "cancellation":
            title = f"🚨 {mode_title} Cancellation Alert"
            msg = f"Your scheduled {mode_title} service ({src} ➔ {dst}) has been cancelled. Your current itinerary can no longer be completed as planned."
            dedup_key = f"{trip_id}:cancellation:{mode}"

            now_dt = datetime.now()
            issued_at = now_dt.isoformat()
            expected_impact = issued_at

            n_data = {
                "notification_id": f"NOTIF-CNC-{uuid.uuid4().hex[:8]}",
                "trip_id": trip_id,
                "event_type": "cancellation",
                "severity": "critical",
                "title": title,
                "message": msg,
                "status": "ACTIVE",
                "lead_time_minutes": 0,
                "expected_time": expected_impact,
                "created_at": issued_at,
                "read": False,
                "deduplication_key": dedup_key
            }

            saved = save_notification(n_data, db_path=actual_db_path)
            if saved:
                created_notifications.append(saved)
                send_push_notification(title, msg, subscription_info, {"trip_id": trip_id, "action": "find_alternatives"})

    # 4. EVALUATE TRAFFIC DISRUPTIONS
    traffic_signals = []
    if eval_traffic:
        traffic_signals.append(eval_traffic)
    for d in disruptions:
        if str(d.get("event_type") or "").lower() == "traffic_disruption":
            traffic_signals.append("traffic_disruption")

    for tf in traffic_signals:
        tf_clean = str(tf).lower()
        if tf_clean in ["heavy traffic", "major congestion", "traffic_disruption", "heavy_traffic"]:
            title = "⚠️ Heavy Traffic Expected"
            msg = f"Heavy traffic congestion predicted along route from {src} to {dst}. Travel time may increase."
            dedup_key = f"{trip_id}:traffic:congestion"

            now_dt = datetime.now()
            issued_at = now_dt.isoformat()
            lt = 45
            expected_impact = (now_dt + timedelta(minutes=lt)).isoformat()

            n_data = {
                "notification_id": f"NOTIF-TRF-{uuid.uuid4().hex[:8]}",
                "trip_id": trip_id,
                "event_type": "traffic_disruption",
                "severity": "medium",
                "title": title,
                "message": msg,
                "status": "WARNING_SENT",
                "lead_time_minutes": lt,
                "expected_time": expected_impact,
                "created_at": issued_at,
                "read": False,
                "deduplication_key": dedup_key
            }

            saved = save_notification(n_data, db_path=actual_db_path)
            if saved:
                created_notifications.append(saved)
                send_push_notification(title, msg, subscription_info, {"trip_id": trip_id, "action": "view_route"})

    return created_notifications

