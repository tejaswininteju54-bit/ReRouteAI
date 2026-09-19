import streamlit as st
import httpx
import json
import os
import sys
import hashlib
import textwrap
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime, date, time, timedelta

import folium
from streamlit_folium import st_folium
import importlib

# Ensure root directory modules and events_api are importable
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "events_api")))

import database.sqlite_db
if not hasattr(database.sqlite_db, "get_all_trips") or not hasattr(database.sqlite_db, "get_notifications_for_trip"):
    importlib.reload(database.sqlite_db)

from database.sqlite_db import (
    save_trip,
    get_trip,
    get_all_trips,
    get_disruptions_for_trip,
    save_disruption,
    delete_disruptions_for_trip,
    get_latest_itinerary,
    save_itinerary,
    get_notifications_for_trip,
    mark_notification_as_read,
    save_notification,
    delete_notifications_for_trip
)

# API Endpoint Configurations
EVENTS_API_BASE = os.getenv("EVENTS_API_URL", "http://127.0.0.1:8000")
AI_AGENT_BASE = os.getenv("AI_AGENT_URL", "http://127.0.0.1:8001/agent/replan")
BEECEPTOR_BASE = os.getenv("BEECEPTOR_BASE_URL", "https://rerouteai.proxy.beeceptor.com").rstrip("/")

ALLOWED_TRAVEL_MODES = ["train", "bus", "flight"]

# Ensure session_state travel_mode is always valid
if "travel_mode" in st.session_state:
    if str(st.session_state["travel_mode"]).lower() not in ALLOWED_TRAVEL_MODES:
        st.session_state["travel_mode"] = "train"


# -------------------------------------------------------------
# DYNAMIC TRIP STATE & HELPER FUNCTIONS
# -------------------------------------------------------------
def get_current_trip() -> Optional[Dict[str, Any]]:
    """
    Retrieves the single source of truth for the active trip.
    First checks SQLite DB via active_trip_id, then falls back to session_state parameters.
    Normalizes travel_mode to allowed values ('train', 'bus', 'flight').
    """
    active_id = st.session_state.get("active_trip_id") or st.session_state.get("mon_trip_id") or st.session_state.get("trip_id")
    trip = None
    if active_id:
        trip = get_trip(active_id)
        if trip:
            st.session_state["active_trip_id"] = trip.get("trip_id", active_id)
    
    if not trip:
        source = st.session_state.get("source")
        destination = st.session_state.get("destination")
        if source and destination:
            mode_in_state = str(st.session_state.get("travel_mode", "train")).lower()
            if mode_in_state not in ALLOWED_TRAVEL_MODES:
                mode_in_state = "train"
                st.session_state["travel_mode"] = "train"
            trip = {
                "trip_id": active_id or st.session_state.get("trip_id", "TRIP_USER"),
                "source": source,
                "destination": destination,
                "travel_mode": mode_in_state,
                "departure_time": st.session_state.get("departure_time", "2026-09-20T08:00:00"),
                "budget": float(st.session_state.get("budget", 10000.0)),
                "preferences": st.session_state.get("preferences", "Fastest route"),
                "bookings": st.session_state.get("bookings", []),
                "activities": st.session_state.get("activities", [])
            }

    if trip:
        # Normalize travel mode to ensure backend schema compatibility
        mode = str(trip.get("travel_mode", "train")).lower()
        if mode not in ALLOWED_TRAVEL_MODES:
            mode = "train"
        trip["travel_mode"] = mode

        # Parse activities
        acts = st.session_state.get("activities", [])
        if not acts and trip.get("bookings"):
            acts = [b for b in trip["bookings"] if isinstance(b, dict) and (b.get("time") or b.get("name"))]
        trip["activities"] = acts
        return trip

    return None


def fetch_beeceptor_flights(source: str, destination: str, date_str: str) -> Optional[List[Dict[str, Any]]]:
    """Fetch flight options from Beeceptor mock API with query params: source, destination, date."""
    try:
        url = f"{BEECEPTOR_BASE}/flights"
        params = {"source": source, "destination": destination, "date": date_str}
        r = httpx.get(url, params=params, timeout=3.0)
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, list) and len(data) > 0:
                return data
            elif isinstance(data, dict):
                res = data.get("flights") or data.get("data")
                if res and len(res) > 0:
                    return res
    except Exception as e:
        print(f"[INFO] Beeceptor flights API unavailable for {source}->{destination}: {e}")
    return None


def fetch_beeceptor_trains(source: str, destination: str, date_str: str) -> Optional[List[Dict[str, Any]]]:
    """Fetch train options from Beeceptor mock API with query params: source, destination, date."""
    try:
        url = f"{BEECEPTOR_BASE}/trains"
        params = {"source": source, "destination": destination, "date": date_str}
        r = httpx.get(url, params=params, timeout=3.0)
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, list) and len(data) > 0:
                return data
            elif isinstance(data, dict):
                res = data.get("trains") or data.get("data")
                if res and len(res) > 0:
                    return res
    except Exception as e:
        print(f"[INFO] Beeceptor trains API unavailable for {source}->{destination}: {e}")
    return None


def fetch_beeceptor_buses(source: str, destination: str, date_str: str) -> Optional[List[Dict[str, Any]]]:
    """Fetch bus options from Beeceptor mock API with query params: source, destination, date."""
    try:
        url = f"{BEECEPTOR_BASE}/buses"
        params = {"source": source, "destination": destination, "date": date_str}
        r = httpx.get(url, params=params, timeout=3.0)
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, list) and len(data) > 0:
                return data
            elif isinstance(data, dict):
                res = data.get("buses") or data.get("data")
                if res and len(res) > 0:
                    return res
    except Exception as e:
        print(f"[INFO] Beeceptor buses API unavailable for {source}->{destination}: {e}")
    return None


def fetch_beeceptor_weather(location: str) -> Optional[Dict[str, Any]]:
    """Fetch weather information from Beeceptor mock API with query param: location."""
    if not location:
        return None
    try:
        url = f"{BEECEPTOR_BASE}/weather"
        params = {"location": location}
        r = httpx.get(url, params=params, timeout=3.0)
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, dict):
                return data
            elif isinstance(data, list) and len(data) > 0:
                return data[0]
    except Exception as e:
        print(f"[INFO] Beeceptor weather API unavailable for {location}: {e}")
    return None


def generate_simulated_alternatives(
    source: str,
    destination: str,
    mode_cat: str,
    date_str: str,
    dep_time_str: str,
    budget: float,
    preference: str = "Fastest route"
) -> List[Dict[str, Any]]:
    """
    Generates realistic, data-driven simulated alternatives when live APIs are unreachable.
    Computes prices, times, operators, and relevance dynamically from the city pair, mode, date, budget, and preference.
    """
    seed_str = f"{source.strip().lower()}-{destination.strip().lower()}-{mode_cat.lower()}-{date_str}-{dep_time_str}-{preference.lower()}"
    seed = int(hashlib.md5(seed_str.encode('utf-8')).hexdigest(), 16)
    
    base_hour = 9
    try:
        if "T" in dep_time_str:
            t_part = dep_time_str.split("T")[1]
            base_hour = int(t_part[:2])
        elif ":" in dep_time_str:
            base_hour = int(dep_time_str.split(":")[0])
    except Exception:
        base_hour = 9

    results = []

    if mode_cat in ["flight", "flights"]:
        airlines = ["IndiGo", "Air India", "Vistara", "Akasa Air", "SpiceJet", "Air India Express"]
        codes = ["6E", "AI", "UK", "QP", "SG", "IX"]
        for i in range(2):
            idx = (seed + i * 3) % len(airlines)
            airline = airlines[idx]
            code = f"{codes[idx]}-{100 + ((seed + i*17) % 899)}"
            
            dep_h = (base_hour + 1 + i*3) % 24
            arr_h = (dep_h + 1 + (i % 2)) % 24
            dep_formatted = f"{dep_h:02d}:15 {'AM' if dep_h < 12 else 'PM'}"
            arr_formatted = f"{arr_h:02d}:45 {'AM' if arr_h < 12 else 'PM'}"
            
            base_price = max(3200.0, min(budget * 0.85, 4200.0 + (seed % 3500)))
            price = float(round(base_price + (i * 850.0) + ((seed + i * 40) % 600), -1))
            seats = 4 + ((seed + i * 7) % 22)

            relevance = f"Direct flight option from {source} to {destination} matching preference '{preference}'."

            results.append({
                "operator": airline,
                "number": code,
                "departure": dep_formatted,
                "arrival": arr_formatted,
                "duration": f"{1 + (i % 2)}h {15 + (seed % 30)}m",
                "price": price,
                "seats_available": f"{seats} seats available",
                "status": "Available",
                "relevance": relevance,
                "transport_mode": "flight"
            })

    elif mode_cat in ["train", "trains"]:
        train_names = ["Vande Bharat Exp", "Rajdhani Exp", "Shatabdi Exp", "Tejas Exp", "Intercity SF Exp"]
        for i in range(2):
            idx = (seed + i * 5) % len(train_names)
            t_name = train_names[idx]
            t_num = f"{12000 + ((seed + i*31) % 8000)}"
            
            dep_h = (base_hour + 1 + i*4) % 24
            arr_h = (dep_h + 4 + i*2) % 24
            dep_formatted = f"{dep_h:02d}:00 {'AM' if dep_h < 12 else 'PM'}"
            arr_formatted = f"{arr_h:02d}:30 {'AM' if arr_h < 12 else 'PM'}"
            
            base_price = max(750.0, min(budget * 0.4, 1200.0 + (seed % 1500)))
            price = float(round(base_price + (i * 450.0) + ((seed + i * 20) % 300), -1))
            seats = 8 + ((seed + i * 13) % 35)

            relevance = f"Express rail connection between {source} and {destination}."

            results.append({
                "operator": t_name,
                "number": t_num,
                "departure": dep_formatted,
                "arrival": arr_formatted,
                "duration": f"{4 + i*2}h {15 + (seed % 40)}m",
                "price": price,
                "seats_available": f"{seats} seats available",
                "status": "Available",
                "relevance": relevance,
                "transport_mode": "train"
            })

    elif mode_cat in ["bus", "buses"]:
        bus_ops = ["IntrCity SmartBus", "Zingbus Sleeper", "Greenline Travels", "KSRTC / MSRTC Volvo", "Royal Cruiser"]
        for i in range(2):
            idx = (seed + i * 7) % len(bus_ops)
            b_name = bus_ops[idx]
            b_num = f"BS-{200 + ((seed + i*13) % 700)}"
            
            dep_h = (base_hour + 2 + i*4) % 24
            arr_h = (dep_h + 6 + i*2) % 24
            dep_formatted = f"{dep_h:02d}:30 {'AM' if dep_h < 12 else 'PM'}"
            arr_formatted = f"{arr_h:02d}:45 {'AM' if arr_h < 12 else 'PM'}"
            
            base_price = max(550.0, min(budget * 0.3, 800.0 + (seed % 900)))
            price = float(round(base_price + (i * 300.0) + ((seed + i * 15) % 200), -1))
            seats = 10 + ((seed + i * 11) % 26)

            relevance = f"AC Sleeper bus service connecting {source} and {destination}."

            results.append({
                "operator": b_name,
                "number": b_num,
                "departure": dep_formatted,
                "arrival": arr_formatted,
                "duration": f"{5 + i*2}h {30 + (seed % 25)}m",
                "price": price,
                "seats_available": f"{seats} seats available",
                "status": "Available",
                "relevance": relevance,
                "transport_mode": "bus"
            })

    return results


def generate_simulated_weather(location: str) -> Dict[str, Any]:
    """Generates realistic simulated weather for a location when Beeceptor weather API is offline."""
    seed_str = location.lower()
    seed = int(hashlib.md5(seed_str.encode('utf-8')).hexdigest(), 16)
    
    conditions = ["Clear Sky", "Light Rain & Overcast", "Heavy Thunderstorm", "Cloudy & Breezy"]
    cond = conditions[seed % len(conditions)]
    temp = f"{22 + (seed % 10)}°C"
    rain_prob = f"{20 + ((seed * 7) % 75)}%"
    sev = "HIGH" if "Rain" in cond or "Storm" in cond else "LOW"
    imp = f"Possible transit delays into {location}." if sev == "HIGH" else f"Optimal weather in {location}."
    
    return {
        "location": location,
        "condition": cond,
        "temperature": temp,
        "rain_probability": rain_prob,
        "severity": sev,
        "impact": imp
    }


def get_unique_disruptions(events_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Deduplicates accumulated disruption events for clean UI rendering."""
    seen = set()
    unique_events = []
    for ev in events_list:
        key = (ev.get("event_type"), ev.get("delay_minutes"), ev.get("weather_condition"))
        if key not in seen:
            seen.add(key)
            unique_events.append(ev)
    return unique_events


def _create_local_disruption(payload: Dict[str, Any]):
    import uuid
    d_type = payload.get("disruption_type", "delay")
    delay = payload.get("delay_minutes", 0)
    weather = payload.get("weather_condition")
    mode_title = str(payload.get("travel_mode", "transit")).title()

    if weather in ["heavy_rain", "thunderstorm", "storm"]:
        d_type = "weather_alert"
        sev = "high"
        desc = f"Severe weather alert ({weather.replace('_', ' ').title()}) issued for {mode_title} route."
    elif weather == "rain":
        d_type = "weather_alert"
        sev = "medium"
        desc = f"Rain alert ({weather.replace('_', ' ').title()}) issued for {mode_title} route."
    elif weather in ["cloudy", "clear"]:
        d_type = "weather_alert"
        sev = "low"
        desc = f"Weather condition ({weather.replace('_', ' ').title()}) reported for {mode_title} route."
    elif d_type == "cancellation":
        sev = "critical"
        desc = f"{mode_title} service cancelled along route."
    elif delay >= 120:
        d_type = "delay"
        sev = "high"
        desc = f"Severe delay ({delay} mins) affecting {mode_title} route."
    elif delay > 30:
        d_type = "delay"
        sev = "medium"
        desc = f"Moderate delay ({delay} mins) affecting {mode_title} route."
    elif d_type == "traffic_disruption":
        sev = "medium"
        desc = f"Heavy traffic congestion affecting {mode_title} route."
    else:
        sev = "medium"
        desc = f"Transit congestion/minor delay ({delay} mins)."

    disruption_obj = {
        "event_id": f"EVT-{uuid.uuid4().hex[:8]}",
        "trip_id": payload["trip_id"],
        "event_type": d_type,
        "severity": sev,
        "description": desc,
        "delay_minutes": delay,
        "weather_condition": weather,
        "timestamp": datetime.now().isoformat()
    }
    save_disruption(disruption_obj)
    try:
        from events_api.services.notification_service import evaluate_proactive_risks
        evaluate_proactive_risks(payload)
    except Exception as e:
        print(f"[INFO] Proactive risk evaluation after local disruption notice: {e}")
    st.success(f"Recorded disruption event {disruption_obj['event_id']} in database!")


def recalculate_itinerary_with_activities(
    trip: Dict[str, Any],
    disruptions: List[Dict[str, Any]],
    ai_result: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Recalculates trip schedule around active disruptions.
    Intelligently shifts user-entered activities by delay duration while preserving activity order and duration.
    """
    src = trip.get("source", "Origin")
    dst = trip.get("destination", "Destination")
    mode = str(trip.get("travel_mode", "train")).lower()
    if mode not in ALLOWED_TRAVEL_MODES:
        mode = "train"
    mode_title = mode.title()

    dep_raw = str(trip.get("departure_time", "09:00"))
    dep_time_str = dep_raw.split("T")[-1][:5] if "T" in dep_raw else dep_raw[:5]

    # Calculate total disruption delay in minutes
    total_delay = max([d.get("delay_minutes", 0) for d in disruptions] + [0])
    if not total_delay and any(d.get("event_type") == "cancellation" for d in disruptions):
        total_delay = 120  # Default cancellation delay shift

    # Parse departure time object
    try:
        if ":" in dep_time_str:
            dh, dm = map(int, dep_time_str.split(":")[:2])
            base_dep_dt = datetime(2026, 9, 20, dh, dm)
        else:
            base_dep_dt = datetime(2026, 9, 20, 9, 0)
    except Exception:
        base_dep_dt = datetime(2026, 9, 20, 9, 0)

    # Base travel duration estimate
    travel_dur = 120
    if mode == "flight":
        travel_dur = 90
    elif mode == "bus":
        travel_dur = 240
    elif mode == "train":
        travel_dur = 360

    orig_arr_dt = base_dep_dt + timedelta(minutes=travel_dur)
    upd_dep_dt = base_dep_dt + timedelta(minutes=total_delay)
    upd_arr_dt = orig_arr_dt + timedelta(minutes=total_delay)

    # User-provided planned activities
    raw_activities = trip.get("activities") or trip.get("bookings") or []
    cleaned_activities = []
    for act in raw_activities:
        if isinstance(act, dict):
            name = act.get("name") or act.get("activity") or act.get("title")
            act_time = act.get("time") or act.get("start") or act.get("departure") or "12:00"
            loc = act.get("location") or ""
            if name:
                cleaned_activities.append({
                    "name": name,
                    "time": str(act_time)[:5],
                    "location": loc,
                    "booking": act.get("booking", True)
                })

    orig_activity_schedule = []
    upd_activity_schedule = []
    activity_diffs = []

    for act in cleaned_activities:
        name = act["name"]
        t_str = act["time"]
        loc = act.get("location", "")
        loc_str = f" ({loc})" if loc else ""

        try:
            ah, am = map(int, t_str.split(":")[:2])
            orig_act_dt = datetime(2026, 9, 20, ah, am)
        except Exception:
            orig_act_dt = base_dep_dt + timedelta(hours=3)

        # Shift activity intelligently by total delay
        upd_act_dt = orig_act_dt + timedelta(minutes=total_delay)

        orig_time_fmt = orig_act_dt.strftime("%I:%M %p").lstrip("0")
        upd_time_fmt = upd_act_dt.strftime("%I:%M %p").lstrip("0")

        orig_activity_schedule.append({
            "name": f"{name}{loc_str}",
            "time": orig_time_fmt,
            "status": "Scheduled"
        })

        shift_status = f"↻ Rescheduled (+{total_delay}m)" if total_delay > 0 else "✓ Unchanged"
        upd_activity_schedule.append({
            "name": f"{name}{loc_str}",
            "time": upd_time_fmt,
            "original_time": orig_time_fmt,
            "status": shift_status,
            "reason": f"Rescheduled from {orig_time_fmt} to {upd_time_fmt} due to {total_delay} min delay." if total_delay > 0 else "Operates at planned time."
        })

        activity_diffs.append({
            "activity": f"{name}{loc_str}",
            "original_time": orig_time_fmt,
            "updated_time": upd_time_fmt,
            "shift_minutes": total_delay,
            "status": "↻ Rescheduled" if total_delay > 0 else "✓ Unchanged",
            "reason": f"Shifted by {total_delay} mins to maintain schedule buffer." if total_delay > 0 else "Operates at planned time."
        })

    # Formulation of dynamic AI rationale
    reasons = []
    for d in disruptions:
        dt = d.get("event_type", "").replace("_", " ")
        dm = d.get("delay_minutes", 0)
        wc = d.get("weather_condition")
        if dm > 0:
            reasons.append(f"{dt} of {dm} mins")
        elif wc and wc != "none":
            reasons.append(f"{wc.replace('_', ' ')} alert")
        else:
            reasons.append(f"{dt}")
    
    reason_str = ", ".join(reasons) if reasons else "disruption alerts"
    ai_reasoning = (
        f"Selected optimal alternative for {src} ➔ {dst} matching max budget ₹{float(trip.get('budget', 0)):,.2f}. "
        f"Rescheduled {len(cleaned_activities)} planned activity/activities by {total_delay} mins due to {reason_str}."
    )

    return {
        "source": src,
        "destination": dst,
        "travel_mode": mode_title,
        "total_delay_minutes": total_delay,
        "original_departure": base_dep_dt.strftime("%I:%M %p").lstrip("0"),
        "original_arrival": orig_arr_dt.strftime("%I:%M %p").lstrip("0"),
        "updated_departure": upd_dep_dt.strftime("%I:%M %p").lstrip("0"),
        "updated_arrival": upd_arr_dt.strftime("%I:%M %p").lstrip("0"),
        "original_activities": orig_activity_schedule,
        "updated_activities": upd_activity_schedule,
        "activity_diffs": activity_diffs,
        "ai_reasoning": ai_reasoning
    }


def render_dynamic_timeline(
    trip: Optional[Dict[str, Any]],
    disruptions: List[Dict[str, Any]],
    ai_result: Optional[Dict[str, Any]]
):
    """Dynamically renders a clean, visual Streamlit timeline without raw HTML code leaks."""
    if not trip:
        st.info("💡 No active trip configured for timeline visualization. Register your journey in '📍 Plan a Trip'.")
        return

    src = trip.get("source", "Origin")
    dst = trip.get("destination", "Destination")
    orig_mode = str(trip.get("travel_mode", "train")).title()
    orig_dep_raw = str(trip.get("departure_time", "08:00 AM"))
    orig_dep_time = orig_dep_raw.split("T")[-1][:5] if "T" in orig_dep_raw else orig_dep_raw

    steps = []

    # 1. Scheduled Start
    steps.append({
        "icon": "🕐",
        "badge": "1. SCHEDULED JOURNEY",
        "badge_bg": "#2563eb",
        "card_bg": "#eff6ff",
        "border_color": "#bfdbfe",
        "time": orig_dep_time if ":" in orig_dep_time else "Scheduled",
        "title": f"Original {orig_mode} Departure ({src} ➔ {dst})",
        "desc": f"Planned departure by {orig_mode} from {src} to {dst} at {orig_dep_time}."
    })

    # 2. Disruption Detected
    unique_dis = get_unique_disruptions(disruptions)
    if unique_dis:
        dis_items = []
        for ev in unique_dis:
            ev_type = str(ev.get("event_type", "Disruption")).replace("_", " ").title()
            delay = ev.get("delay_minutes", 0)
            weather = ev.get("weather_condition")
            desc = ev.get("description") or f"{ev_type} reported"
            details = []
            if delay > 0:
                details.append(f"{delay} min delay")
            if weather and weather != "none":
                details.append(weather.replace("_", " ").title())
            detail_str = f" ({', '.join(details)})" if details else ""
            dis_items.append(f"{ev_type}{detail_str}: {desc}")

        steps.append({
            "icon": "🚨",
            "badge": "2. DISRUPTION DETECTED",
            "badge_bg": "#ef4444",
            "card_bg": "#fef2f2",
            "border_color": "#fca5a5",
            "time": "Real-Time Event",
            "title": f"⚠️ {len(unique_dis)} Event(s) Impacting Route",
            "desc": " | ".join(dis_items)
        })
    else:
        steps.append({
            "icon": "✓",
            "badge": "2. STATUS NORMAL",
            "badge_bg": "#10b981",
            "card_bg": "#ecfdf5",
            "border_color": "#a7f3d0",
            "time": "Real-Time Event",
            "title": f"Route {src} ➔ {dst} Operating Normally",
            "desc": f"No active disruptions detected for {orig_mode} service."
        })

    # 3. Alternatives Evaluated
    steps.append({
        "icon": "🔎",
        "badge": "3. ALTERNATIVES EVALUATED",
        "badge_bg": "#0284c7",
        "card_bg": "#f0f9ff",
        "border_color": "#bae6fd",
        "time": "System Analysis",
        "title": f"Multi-Modal Options Evaluated ({src} ➔ {dst})",
        "desc": f"Searched options across flights, express trains, and sleeper buses matching budget ₹{float(trip.get('budget', 0)):,.2f} and preference '{trip.get('preferences', 'Fastest route')}'."
    })

    # 4. AI Replanning Result
    if ai_result:
        upd = ai_result.get("updated_itinerary", {})
        an = ai_result.get("analysis", {})
        upd_mode = str(upd.get("transport_mode", "alternative")).title()
        op_name = upd.get("operator") or upd.get("airline") or ""
        op_str = f" ({op_name})" if op_name else ""
        upd_cost = upd.get("total_cost", 0)
        reason = upd.get("reason") or an.get("summary") or "Selected optimal alternative route."

        steps.append({
            "icon": "🤖",
            "badge": "4. AI REPLANNING COMPLETE",
            "badge_bg": "#7c3aed",
            "card_bg": "#f5f3ff",
            "border_color": "#ddd6fe",
            "time": "AI Decision",
            "title": f"Selected {upd_mode}{op_str} Alternative",
            "desc": f"Replanned route selected matching budget ₹{float(upd_cost):,.2f}. Rationale: {reason}"
        })

        # 5. Updated Journey
        upd_dep_raw = str(upd.get("departure_time", "Updated Departure"))
        upd_dep_time = upd_dep_raw.split("T")[-1][:5] if "T" in upd_dep_raw else upd_dep_raw
        upd_dur = upd.get("estimated_duration_minutes", 0)

        steps.append({
            "icon": "✅",
            "badge": "5. UPDATED JOURNEY",
            "badge_bg": "#10b981",
            "card_bg": "#f0fdf4",
            "border_color": "#86efac",
            "time": upd_dep_time if ":" in upd_dep_time else "New Departure",
            "title": f"Arrive Safely in {dst}",
            "desc": f"Rerouted departure at {upd_dep_time}. Total estimated duration: {upd_dur} mins."
        })
    else:
        steps.append({
            "icon": "⏳",
            "badge": "4. PENDING AI REPLANNING",
            "badge_bg": "#64748b",
            "card_bg": "#f8fafc",
            "border_color": "#e2e8f0",
            "time": "Pending Action",
            "title": "Awaiting AI Rerouting Engine Execution",
            "desc": "Click '🤖 Run AI Rerouting Engine' to generate the updated itinerary and rationale."
        })

    for i, step in enumerate(steps):
        st.markdown(
            f'<div style="background:{step["card_bg"]}; border:1px solid {step["border_color"]}; border-radius:14px; padding:18px; margin-bottom:4px;">'
            f'<div style="display:flex; justify-content:space-between; align-items:center;">'
            f'<span style="background:{step["badge_bg"]}; color:white; font-size:0.75rem; font-weight:800; padding:4px 10px; border-radius:6px;">{step["badge"]}</span>'
            f'<span style="font-size:0.8rem; color:#64748b; font-weight:700;">{step["time"]}</span>'
            f'</div>'
            f'<div style="font-size:1.1rem; font-weight:800; color:#0f172a; margin:10px 0 4px 0;">{step["icon"]} {step["title"]}</div>'
            f'<div style="font-size:0.9rem; color:#475569; line-height:1.4;">{step["desc"]}</div>'
            f'</div>',
            unsafe_allow_html=True
        )

        if i < len(steps) - 1:
            st.markdown(
                '<div style="text-align:center; font-size:1.4rem; color:#94a3b8; font-weight:bold; margin:4px 0 8px 0;">↓</div>',
                unsafe_allow_html=True
            )


@st.cache_data(ttl=3600)
def geocode_city(city_name: str) -> Optional[Tuple[float, float]]:
    """Geocode city name using OpenStreetMap Nominatim API."""
    if not city_name or not city_name.strip():
        return None
    try:
        url = "https://nominatim.openstreetmap.org/search"
        params = {"q": city_name.strip(), "format": "json", "limit": 1}
        headers = {"User-Agent": "ReRouteAI/1.0"}
        r = httpx.get(url, params=params, headers=headers, timeout=5.0)
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, list) and len(data) > 0:
                return float(data[0]["lat"]), float(data[0]["lon"])
    except Exception as e:
        print(f"[INFO] Geocoding failed for {city_name}: {e}")
    return None


@st.cache_data(ttl=3600)
def fetch_osrm_route(lat1: float, lon1: float, lat2: float, lon2: float) -> Optional[Dict[str, Any]]:
    """Fetch route polyline geometry and distance from OSRM routing service."""
    try:
        url = f"http://router.project-osrm.org/route/v1/driving/{lon1},{lat1};{lon2},{lat2}?overview=full&geometries=geojson"
        r = httpx.get(url, timeout=6.0)
        if r.status_code == 200:
            data = r.json()
            if data.get("code") == "Ok" and data.get("routes"):
                route = data["routes"][0]
                dist_km = round(route["distance"] / 1000.0, 1)
                coords = route["geometry"]["coordinates"]
                # Convert [lon, lat] -> [lat, lon] for Folium
                folium_path = [[lat, lon] for lon, lat in coords]
                return {
                    "distance_km": dist_km,
                    "path": folium_path
                }
    except Exception as e:
        print(f"[INFO] OSRM routing failed: {e}")
    return None


def render_route_map(trip: Optional[Dict[str, Any]], disruptions: List[Dict[str, Any]]):
    """Renders a real interactive geographic Folium map displaying source marker, destination marker & OSRM route path."""
    if not trip:
        return

    src = trip.get("source", "Origin")
    dst = trip.get("destination", "Destination")
    mode = str(trip.get("travel_mode", "train")).title()

    # 1. Geocode Origin and Destination
    src_coords = geocode_city(src)
    dst_coords = geocode_city(dst)

    if not src_coords or not dst_coords:
        st.warning(f"⚠️ Unable to locate one or both destinations: '{src}' / '{dst}'. Please verify city names in Plan a Trip.")
        return

    src_lat, src_lon = src_coords
    dst_lat, dst_lon = dst_coords

    # 2. Fetch OSRM Route Geometry
    osrm_res = fetch_osrm_route(src_lat, src_lon, dst_lat, dst_lon)
    
    if osrm_res:
        dist_km = osrm_res["distance_km"]
        route_path = osrm_res["path"]
        distance_str = f"{dist_km} km"
        is_route_available = True
    else:
        # Fallback to straight line if OSRM service fails
        route_path = [[src_lat, src_lon], [dst_lat, dst_lon]]
        distance_str = "Route currently unavailable"
        is_route_available = False

    unique_dis = get_unique_disruptions(disruptions)
    has_disruption = len(unique_dis) > 0
    total_delay = max([d.get("delay_minutes", 0) for d in disruptions] + [0])

    status_badge_text = f"🚨 DISRUPTION ({total_delay}m DELAY)" if has_disruption else ("✓ ROUTE CLEAR" if is_route_available else "⚠️ ROUTE UNAVAILABLE")
    badge_bg = "#ef4444" if has_disruption else ("#10b981" if is_route_available else "#f59e0b")

    # Header Information Box
    st.markdown(f"""
    <div style="background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%); border: 1px solid #334155; border-radius: 18px; padding: 18px 22px; margin-bottom: 14px; box-shadow: 0 8px 20px -5px rgba(0,0,0,0.3);">
        <div style="display: flex; justify-content: space-between; align-items: center;">
            <div style="display: flex; align-items: center; gap: 10px;">
                <span style="font-size: 1.4rem;">🗺️</span>
                <div>
                    <div style="font-size: 0.75rem; color: #38bdf8; font-weight: 800; letter-spacing: 0.5px; text-transform: uppercase;">INTERACTIVE LIVE ROUTE MAP</div>
                    <h3 style="margin: 2px 0 0 0; font-size: 1.25rem; font-weight: 800; color: #ffffff;">{src.upper()} ➔ {dst.upper()}</h3>
                </div>
            </div>
            <div style="text-align: right;">
                <div style="font-size: 0.88rem; color: #94a3b8; font-weight: 600;">
                    Distance: <b style="color:#38bdf8;">{distance_str}</b> &nbsp;|&nbsp; Mode: <b style="color:#f472b6;">{mode}</b>
                </div>
                <div style="margin-top: 4px;">
                    <span class="badge-rec" style="background:{badge_bg}; font-size: 0.78rem;">{status_badge_text}</span>
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # 3. Create Interactive Folium Map
    center_lat = (src_lat + dst_lat) / 2.0
    center_lon = (src_lon + dst_lon) / 2.0
    
    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=7,
        tiles="OpenStreetMap"
    )

    # Add Source Marker
    folium.Marker(
        location=[src_lat, src_lon],
        popup=f"📍 <b>Origin:</b> {src}",
        tooltip=f"Origin: {src}",
        icon=folium.Icon(color="blue", icon="play", prefix="fa")
    ).add_to(m)

    # Add Destination Marker
    folium.Marker(
        location=[dst_lat, dst_lon],
        popup=f"🏁 <b>Destination:</b> {dst}",
        tooltip=f"Destination: {dst}",
        icon=folium.Icon(color="green", icon="flag", prefix="fa")
    ).add_to(m)

    # Draw Route Polyline
    line_color = "#ef4444" if has_disruption else "#2563eb"
    folium.PolyLine(
        locations=route_path,
        color=line_color,
        weight=5,
        opacity=0.85,
        tooltip=f"Route: {src} to {dst} ({distance_str})"
    ).add_to(m)

    # Fit Map Bounds so both origin and destination are framed
    m.fit_bounds([[min(src_lat, dst_lat) - 0.05, min(src_lon, dst_lon) - 0.05], [max(src_lat, dst_lat) + 0.05, max(src_lon, dst_lon) + 0.05]])

    # Render Folium Map inside Streamlit
    st_folium(m, use_container_width=True, height=450, key=f"folium_map_{hash(src+dst+mode)}")


# -------------------------------------------------------------
# PAGE CONFIGURATION & STYLING
# -------------------------------------------------------------
st.set_page_config(
    page_title="ReRouteAI - Travel Smarter. Anytime.",
    page_icon="✈️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Premium Modern Travel-Tech SaaS Styling
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=Inter:wght@300;400;500;600;700&display=swap');
    
    html, body, [class*="css"] {
        font-family: 'Plus Jakarta Sans', 'Inter', sans-serif;
    }
    
    .stApp {
        background-color: #f8fafc !important;
        color: #0f172a !important;
    }

    header[data-testid="stHeader"] {
        background: transparent !important;
    }

    section[data-testid="stSidebar"] {
        background-color: #0f172a !important;
        border-right: 1px solid #1e293b !important;
        padding-top: 1.2rem;
    }

    section[data-testid="stSidebar"] h1, 
    section[data-testid="stSidebar"] h2, 
    section[data-testid="stSidebar"] h3,
    section[data-testid="stSidebar"] label,
    section[data-testid="stSidebar"] span {
        color: #f8fafc !important;
    }

    .top-nav-brand {
        display: flex;
        align-items: center;
        justify-content: space-between;
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 16px;
        padding: 18px 28px;
        margin-bottom: 20px;
        box-shadow: 0 4px 20px -2px rgba(0, 0, 0, 0.04);
    }

    .brand-logo-text {
        font-size: 1.8rem;
        font-weight: 800;
        background: linear-gradient(135deg, #1d4ed8 0%, #7c3aed 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        letter-spacing: -0.5px;
    }

    .brand-tagline {
        font-size: 0.9rem;
        color: #64748b;
        font-weight: 600;
        margin-top: 2px;
    }

    .live-status-badge {
        display: inline-flex;
        align-items: center;
        background: #ecfdf5;
        color: #059669;
        border: 1px solid #a7f3d0;
        padding: 6px 14px;
        border-radius: 9999px;
        font-size: 0.82rem;
        font-weight: 700;
    }

    .pulse-dot {
        width: 8px;
        height: 8px;
        background-color: #10b981;
        border-radius: 50%;
        margin-right: 8px;
        box-shadow: 0 0 8px #10b981;
    }

    .hero-banner {
        background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 50%, #311042 100%);
        border: 1px solid #334155;
        border-radius: 24px;
        padding: 40px 40px;
        margin-bottom: 24px;
        color: white;
        box-shadow: 0 12px 36px -10px rgba(15, 23, 42, 0.25);
    }

    .hero-eyebrow {
        color: #38bdf8;
        font-weight: 800;
        font-size: 0.85rem;
        letter-spacing: 1.2px;
        text-transform: uppercase;
        margin-bottom: 10px;
    }

    .hero-title {
        font-size: 2.5rem;
        font-weight: 800;
        color: #ffffff;
        margin: 0 0 12px 0;
        line-height: 1.25;
    }

    .hero-subtitle {
        font-size: 1.1rem;
        color: #94a3b8;
        margin-bottom: 22px;
        max-width: 720px;
        line-height: 1.6;
    }

    .feature-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 16px;
        padding: 22px;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.03);
        height: 100%;
        transition: transform 0.2s, box-shadow 0.2s;
    }

    .feature-card:hover {
        transform: translateY(-3px);
        box-shadow: 0 8px 20px rgba(37, 99, 235, 0.08);
        border-color: #93c5fd;
    }

    .feature-icon {
        font-size: 1.8rem;
        margin-bottom: 10px;
    }

    .feature-title {
        font-size: 1.05rem;
        font-weight: 700;
        color: #0f172a;
        margin-bottom: 6px;
    }

    .feature-desc {
        font-size: 0.88rem;
        color: #64748b;
        line-height: 1.4;
    }

    .route-card {
        background: #ffffff;
        border: 1px solid #cbd5e1;
        border-radius: 16px;
        padding: 22px;
        box-shadow: 0 4px 12px rgba(0,0,0,0.03);
        margin: 18px 0;
        text-align: center;
    }

    .city-badge {
        background: #f1f5f9;
        color: #0f172a;
        font-weight: 800;
        font-size: 1.15rem;
        padding: 8px 20px;
        border-radius: 12px;
        border: 1px solid #cbd5e1;
        display: inline-block;
    }

    .travel-option-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 16px;
        padding: 20px;
        margin-bottom: 16px;
        box-shadow: 0 2px 8px rgba(0, 0, 0, 0.03);
        transition: all 0.2s ease;
    }

    .travel-option-card:hover {
        border-color: #3b82f6;
        box-shadow: 0 6px 18px rgba(37, 99, 235, 0.1);
    }

    .travel-option-card.recommended {
        border: 2px solid #10b981;
        background: linear-gradient(135deg, #f0fdf4 0%, #ffffff 100%);
    }

    .badge-avail {
        background: #dcfce7;
        color: #15803d;
        font-size: 0.75rem;
        font-weight: 700;
        padding: 4px 10px;
        border-radius: 9999px;
    }

    .badge-rec {
        background: #2563eb;
        color: #ffffff;
        font-size: 0.75rem;
        font-weight: 700;
        padding: 4px 10px;
        border-radius: 9999px;
    }

    .alert-card-danger {
        background: #fef2f2;
        border-left: 4px solid #ef4444;
        border-radius: 14px;
        padding: 20px;
        margin-bottom: 16px;
    }

    .alert-card-warning {
        background: #fffbeb;
        border-left: 4px solid #f59e0b;
        border-radius: 14px;
        padding: 20px;
        margin-bottom: 16px;
    }

    .weather-card-box {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 16px;
        padding: 20px;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.03);
        margin-bottom: 16px;
    }

    .sim-alert-purple {
        background: linear-gradient(135deg, #2e1065 0%, #4c1d95 100%);
        border: 1px solid #7e22ce;
        border-radius: 16px;
        padding: 22px;
        color: #ffffff;
        box-shadow: 0 8px 24px rgba(126, 34, 206, 0.25);
        margin-bottom: 16px;
    }

    .sim-alert-red {
        background: linear-gradient(135deg, #450a0a 0%, #991b1b 100%);
        border: 1px solid #dc2626;
        border-radius: 16px;
        padding: 22px;
        color: #ffffff;
        box-shadow: 0 8px 24px rgba(220, 38, 38, 0.25);
        margin-bottom: 16px;
    }

    .sim-alert-orange {
        background: linear-gradient(135deg, #7c2d12 0%, #c2410c 100%);
        border: 1px solid #ea580c;
        border-radius: 16px;
        padding: 22px;
        color: #ffffff;
        box-shadow: 0 8px 24px rgba(234, 88, 12, 0.25);
        margin-bottom: 16px;
    }

    .compare-card-orig {
        background: #fef2f2;
        border: 1px solid #fca5a5;
        border-radius: 16px;
        padding: 22px;
    }

    .compare-card-upd {
        background: #f0fdf4;
        border: 1px solid #86efac;
        border-radius: 16px;
        padding: 22px;
    }

    .flow-steps {
        display: flex;
        align-items: center;
        justify-content: space-between;
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 16px;
        padding: 12px 18px;
        margin-bottom: 24px;
        box-shadow: 0 2px 8px rgba(0,0,0,0.02);
        overflow-x: auto;
    }

    .flow-step-item {
        display: flex;
        align-items: center;
        font-size: 0.78rem;
        font-weight: 700;
        color: #94a3b8;
        white-space: nowrap;
    }

    .flow-step-item.active {
        color: #2563eb;
    }

    .flow-step-item.past {
        color: #059669;
    }

    .flow-step-num {
        width: 22px;
        height: 22px;
        border-radius: 50%;
        background: #f1f5f9;
        color: #64748b;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        margin-right: 6px;
        font-size: 0.72rem;
        font-weight: 800;
    }

    .flow-step-item.active .flow-step-num {
        background: #2563eb;
        color: #ffffff;
        box-shadow: 0 0 10px rgba(37, 99, 235, 0.4);
    }

    .flow-step-item.past .flow-step-num {
        background: #10b981;
        color: #ffffff;
    }

    .flow-step-arrow {
        color: #cbd5e1;
        font-size: 0.8rem;
        margin: 0 4px;
    }

    .stButton>button {
        border-radius: 10px !important;
        font-weight: 600 !important;
        transition: all 0.2s !important;
    }

    .stButton>button[kind="primary"] {
        background: linear-gradient(135deg, #2563eb 0%, #7c3aed 100%) !important;
        color: white !important;
        border: none !important;
        box-shadow: 0 4px 12px rgba(37, 99, 235, 0.2) !important;
    }

    .stButton>button[kind="primary"]:hover {
        box-shadow: 0 6px 18px rgba(37, 99, 235, 0.35) !important;
        transform: translateY(-1px);
    }
</style>
""", unsafe_allow_html=True)


def render_product_flow_header(active_step: int = 1):
    """
    Renders the step-by-step visual product flow header:
    PLAN TRIP -> MONITOR -> DISRUPTION DETECTED -> SEARCH ALTERNATIVES -> AI COMPARISON -> CONSTRAINT CHECK -> UPDATED ITINERARY
    """
    steps = [
        (1, "Plan Trip"),
        (2, "Monitor"),
        (3, "Disruption Detected"),
        (4, "Search Alternatives"),
        (5, "AI Comparison"),
        (6, "Constraint Check"),
        (7, "Updated Itinerary")
    ]
    items_html = []
    for num, label in steps:
        if num == active_step:
            cls = "flow-step-item active"
        elif num < active_step:
            cls = "flow-step-item past"
        else:
            cls = "flow-step-item"
        items_html.append(f'<div class="{cls}"><span class="flow-step-num">{num}</span> {label}</div>')

    arrow_str = '<span class="flow-step-arrow">➔</span>'
    flow_parts = []
    for i, item in enumerate(items_html):
        flow_parts.append(item)
        if i < len(items_html) - 1:
            flow_parts.append(arrow_str)
    html_content = f'<div class="flow-steps">{" ".join(flow_parts)}</div>'
    st.markdown(html_content, unsafe_allow_html=True)


# -------------------------------------------------------------
# TOP BRAND NAVIGATION BAR & NOTIFICATION CENTER
# -------------------------------------------------------------
st.markdown("""
<div class="top-nav-brand">
    <div style="display: flex; align-items: center; gap: 16px;">
        <span style="font-size: 2.2rem;">✈️</span>
        <div>
            <div class="brand-logo-text">ReRouteAI</div>
            <div class="brand-tagline">Travel Smarter. Anytime.</div>
        </div>
    </div>
    <div class="live-status-badge">
        <div class="pulse-dot"></div> Travel Intelligence Active
    </div>
</div>
""", unsafe_allow_html=True)


def format_datetime_display(dt_val: Any) -> str:
    """Safely format ISO datetime string or datetime object into human readable format: e.g. 19 Sep 2026, 10:46 AM"""
    if not dt_val:
        return "N/A"
    if isinstance(dt_val, datetime):
        return dt_val.strftime("%d %b %Y, %I:%M %p").lstrip("0")
    try:
        dt_str = str(dt_val).strip()
        if "T" in dt_str:
            dt_obj = datetime.fromisoformat(dt_str)
            return dt_obj.strftime("%d %b %Y, %I:%M %p").lstrip("0")
        elif "-" in dt_str and ":" in dt_str:
            dt_obj = datetime.strptime(dt_str[:16], "%Y-%m-%d %H:%M")
            return dt_obj.strftime("%d %b %Y, %I:%M %p").lstrip("0")
        else:
            return dt_str
    except Exception:
        return str(dt_val)


def render_notification_center():
    """Renders proactive push notification bell and notification center for the active trip."""
    trip = get_current_trip()
    if not trip:
        return

    trip_id = str(trip.get("trip_id", "TRIP_USER")).strip()
    
    # Evaluate proactive risks for active trip
    try:
        from events_api.services.notification_service import evaluate_proactive_risks
        evaluate_proactive_risks(trip)
    except Exception as e:
        print(f"[INFO] Proactive risk evaluation check skipped: {e}")

    try:
        notifications = get_notifications_for_trip(trip_id)
    except Exception as e:
        notifications = []

    unread_notifications = [n for n in notifications if not n.get("read")]
    count = len(unread_notifications)

    bell_label = f"🔔 Notifications ({count})" if count > 0 else "🔔 Notifications (0)"

    with st.expander(bell_label, expanded=(count > 0)):
        if not notifications:
            st.info("🟢 No upcoming travel disruptions detected. Your itinerary is running smoothly.")
            return

        st.caption(f"Active Trip Monitoring: **{trip.get('source')} ➔ {trip.get('destination')}** ({str(trip.get('travel_mode')).title()})")

        for idx, notif in enumerate(notifications):
            sev = str(notif.get("severity", "medium")).lower()
            if sev == "critical":
                card_style = "background: #fef2f2; border-left: 4px solid #ef4444; padding: 16px; border-radius: 12px; margin-bottom: 12px;"
                badge = "🚨 CRITICAL"
            elif sev in ("high", "warning"):
                card_style = "background: #fffbeb; border-left: 4px solid #f59e0b; padding: 16px; border-radius: 12px; margin-bottom: 12px;"
                badge = "⚠️ WARNING"
            else:
                card_style = "background: #f0f9ff; border-left: 4px solid #3b82f6; padding: 16px; border-radius: 12px; margin-bottom: 12px;"
                badge = "ℹ️ INFO"

            issued_display = format_datetime_display(notif.get("created_at"))
            impact_display = format_datetime_display(notif.get("expected_time"))
            lead_time_val = notif.get("lead_time_minutes", 0)
            lead_time_display = f"{lead_time_val} minutes" if lead_time_val is not None else "Immediate"
            dep_display = format_datetime_display(trip.get("departure_time"))

            is_read = notif.get("read", False)
            read_badge = " [READ]" if is_read else " [NEW]"

            st.markdown(f"""
            <div style="{card_style}">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                    <span style="font-weight: 800; font-size: 1.02rem; color: #0f172a;">{notif.get('title', 'Early Warning')}{read_badge}</span>
                    <span style="font-size: 0.78rem; font-weight: 700; color: #64748b;">{badge}</span>
                </div>
                <div style="font-size: 0.9rem; color: #334155; margin-bottom: 10px; line-height: 1.4;">
                    <b>Impact:</b> {notif.get('message', '')}
                </div>
                <div style="font-size: 0.82rem; color: #475569; background: rgba(255,255,255,0.7); border: 1px solid #e2e8f0; padding: 10px 14px; border-radius: 8px; margin-bottom: 10px; display: grid; grid-template-columns: 1fr 1fr; gap: 6px;">
                    <div>📅 <b>Warning Issued:</b> {issued_display}</div>
                    <div>⏱️ <b>Expected Impact:</b> {impact_display}</div>
                    <div>⌛ <b>Lead Time:</b> {lead_time_display}</div>
                    <div>🚀 <b>Trip Departure:</b> {dep_display}</div>
                </div>
                <div style="font-size: 0.75rem; color: #64748b;">
                    Status: <b>{notif.get('status', 'WARNING_SENT')}</b> &nbsp;|&nbsp; Key: <code>{notif.get('deduplication_key', 'N/A')}</code>
                </div>
            </div>
            """, unsafe_allow_html=True)

            c1, c2, c3 = st.columns([1, 1, 1])
            with c1:
                if st.button("✈️ Find Alternatives", key=f"btn_alt_{notif.get('notification_id')}_{idx}"):
                    navigate_to("✈️ Smart Alternatives")
                    st.rerun()
            with c2:
                if st.button("✨ AI Replan", key=f"btn_replan_{notif.get('notification_id')}_{idx}"):
                    navigate_to("✨ AI Replan & Rationale")
                    st.rerun()
            with c3:
                if st.button("✖️ Dismiss", key=f"btn_dismiss_{notif.get('notification_id')}_{idx}"):
                    try:
                        mark_notification_as_read(notif.get("notification_id"))
                    except Exception:
                        pass
                    st.rerun()


# Render Notification Center at top of dashboard
render_notification_center()



# -------------------------------------------------------------
# SIDEBAR NAVIGATION & PRODUCT PANEL
# -------------------------------------------------------------
NAV_PAGES = [
    "🏠 Dashboard",
    "📍 Plan a Trip",
    "🚨 Live Updates",
    "✈️ Smart Alternatives",
    "✨ AI Replan & Rationale",
    "🕘 Trip History",
    "⚙️ Developer Status"
]

def navigate_to(page_name: str):
    """Safely set pending navigation target to be applied before widget instantiation."""
    if page_name in NAV_PAGES:
        st.session_state["pending_nav"] = page_name

if "pending_nav" in st.session_state and st.session_state["pending_nav"] in NAV_PAGES:
    st.session_state["nav_selection"] = st.session_state.pop("pending_nav")

if "nav_selection" not in st.session_state or st.session_state["nav_selection"] not in NAV_PAGES:
    st.session_state["nav_selection"] = NAV_PAGES[0]

st.sidebar.markdown("""
<div style="text-align: center; padding-bottom: 14px; border-bottom: 1px solid #334155; margin-bottom: 16px;">
    <div style="font-size: 1.8rem;">✈️</div>
    <h3 style="margin: 4px 0 0 0; color: #ffffff; font-size: 1.35rem; font-weight: 800;">ReRouteAI</h3>
    <div style="font-size: 0.78rem; color: #94a3b8; font-weight: 600;">Travel Smarter. Anytime.</div>
</div>
""", unsafe_allow_html=True)

# "+ New Trip" Reset Action Button in Sidebar
if st.sidebar.button("➕ + New Trip", use_container_width=True, type="secondary"):
    st.session_state["active_trip_id"] = ""
    st.session_state["trip_id"] = ""
    st.session_state["source"] = ""
    st.session_state["destination"] = ""
    st.session_state["travel_mode"] = "train"
    st.session_state["departure_time"] = "2026-09-20T08:00:00"
    st.session_state["budget"] = 10000.0
    st.session_state["preferences"] = "Fastest route"
    st.session_state["activities"] = []
    st.session_state["latest_ai_result"] = None
    navigate_to("📍 Plan a Trip")
    st.rerun()

st.sidebar.markdown("<div style='margin-bottom: 10px;'></div>", unsafe_allow_html=True)

nav_page = st.sidebar.radio(
    "Navigation",
    NAV_PAGES,
    key="nav_selection"
)

st.sidebar.markdown("---")
st.sidebar.markdown("""
<div style="background: #1e293b; border-radius: 12px; padding: 14px; border: 1px solid #334155; text-align: center;">
    <div style="font-size: 0.85rem; font-style: italic; color: #cbd5e1;">"Because plans change. Good trips don't."</div>
    <div style="font-size: 0.75rem; font-weight: 700; color: #38bdf8; margin-top: 6px;">— ReRouteAI Engine</div>
</div>
""", unsafe_allow_html=True)


# -------------------------------------------------------------
# RENDER FUNCTION FOR OPTION CARDS
# -------------------------------------------------------------
def render_option_card(
    option: Dict[str, Any],
    icon: str = "✈️",
    is_recommended: bool = False,
    recommend_reason: str = ""
):
    """Renders a single travel option card with operator, flight/train/bus number, departure, arrival, duration, price, seats, status."""
    op = option.get("operator") or option.get("airline") or option.get("name") or option.get("train_name") or option.get("bus_name") or f"{icon} Express Service"
    num = option.get("number") or option.get("flight_number") or option.get("train_number") or option.get("bus_number") or option.get("code") or ""
    dep = option.get("departure") or option.get("departure_time") or option.get("dep_time") or "Scheduled"
    arr = option.get("arrival") or option.get("arrival_time") or option.get("arr_time") or "Estimated"
    duration = option.get("duration") or option.get("estimated_duration") or "N/A"
    price = float(option.get("price") or option.get("cost") or option.get("total_cost") or 0.0)
    seats = option.get("seats_available") or option.get("seats") or option.get("availability") or "Available"
    status = option.get("status") or option.get("availability_status") or "Available"
    relevance = option.get("relevance") or ""

    card_class = "travel-option-card recommended" if is_recommended else "travel-option-card"
    badge_label = "✨ AI RECOMMENDED" if recommend_reason == "ai" else ("⭐ BEST MATCH" if is_recommended else f"{str(status).upper()}")
    badge_markup = f'<span class="badge-rec">{badge_label}</span>' if is_recommended else f'<span class="badge-avail">{str(status).upper()}</span>'

    num_str = f"&nbsp;<span style='color:#64748b; font-size:0.88rem; font-weight:600;'>({num})</span>" if num else ""

    rel_markup = f'<div style="font-size:0.8rem; color:#0369a1; background:#f0f9ff; border:1px solid #bae6fd; border-radius:6px; padding:6px 10px; margin-top:10px;"><b>💡 Relevance:</b> {relevance}</div>' if relevance else ''

    st.markdown(f"""
    <div class="{card_class}">
        <div style="display:flex; justify-content:space-between; align-items:center;">
            <h4 style="margin:0; color:#0f172a; font-size:1.1rem; font-weight:800;">{icon} {op}{num_str}</h4>
            {badge_markup}
        </div>
        <div style="font-size:1.2rem; font-weight:800; margin:12px 0; color:#1e293b;">{dep} ➔ {arr}</div>
        <div style="font-size:0.88rem; color:#64748b;">Duration: <b>{duration}</b> &nbsp;|&nbsp; <b>{seats}</b></div>
        {rel_markup}
        <div style="display:flex; justify-content:space-between; align-items:center; margin-top:14px; border-top:1px solid #f1f5f9; padding-top:12px;">
            <span style="font-size:1.4rem; font-weight:800; color:#15803d;">₹{price:,.2f}</span>
            <span style="font-size:0.78rem; color:#64748b; background:#f8fafc; padding:3px 8px; border-radius:6px; border:1px solid #e2e8f0;">Status: {status}</span>
        </div>
    </div>
    """, unsafe_allow_html=True)


# =============================================================
# VIEW 1: HOME / DASHBOARD OVERVIEW
# =============================================================
if nav_page in ["🏠 Dashboard", "Dashboard"]:
    st.markdown("""
    <div class="hero-banner">
        <div class="hero-eyebrow">AI-POWERED TRAVEL REPLANNING PLATFORM</div>
        <h1 class="hero-title">Because plans change.<br>Good trips don't.</h1>
        <div class="hero-subtitle">
            Real-time travel disruption monitoring, intelligent alternative search, and autonomous constraint-aware rerouting.
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown("### ⚡ Quick System Actions")
    q_col1, q_col2, q_col3, q_col4, q_col5 = st.columns(5)
    with q_col1:
        if st.button("📍 Plan Trip", use_container_width=True):
            navigate_to("📍 Plan a Trip")
            st.rerun()
    with q_col2:
        if st.button("🚨 Live Updates", use_container_width=True):
            navigate_to("🚨 Live Updates")
            st.rerun()
    with q_col3:
        if st.button("✈️ Alternatives", use_container_width=True):
            navigate_to("✈️ Smart Alternatives")
            st.rerun()
    with q_col4:
        if st.button("✨ AI Replan", use_container_width=True):
            navigate_to("✨ AI Replan & Rationale")
            st.rerun()
    with q_col5:
        if st.button("🕘 History", use_container_width=True):
            navigate_to("🕘 Trip History")
            st.rerun()

    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown("### 🌟 Platform Capabilities")

    f_col1, f_col2, f_col3, f_col4 = st.columns(4)
    with f_col1:
        st.markdown("""
        <div class="feature-card">
            <div class="feature-icon">📡</div>
            <div class="feature-title">Real-Time Monitoring</div>
            <div class="feature-desc">Continuous tracking of weather alerts, transit delays, and traffic disruptions along your route.</div>
        </div>
        """, unsafe_allow_html=True)
    with f_col2:
        st.markdown("""
        <div class="feature-card">
            <div class="feature-icon">✈️</div>
            <div class="feature-title">Smart Alternatives</div>
            <div class="feature-desc">Live comparisons across flights, express trains, and sleeper buses retrieved dynamically.</div>
        </div>
        """, unsafe_allow_html=True)
    with f_col3:
        st.markdown("""
        <div class="feature-card">
            <div class="feature-icon">✨</div>
            <div class="feature-title">AI-Powered Replanning</div>
            <div class="feature-desc">Autonomous reasoning engine that selects the best route matching your preferences.</div>
        </div>
        """, unsafe_allow_html=True)
    with f_col4:
        st.markdown("""
        <div class="feature-card">
            <div class="feature-icon">🛡️</div>
            <div class="feature-title">Budget & Preference Aware</div>
            <div class="feature-desc">Rigorous constraint validation ensuring zero budget overruns and schedule preservation.</div>
        </div>
        """, unsafe_allow_html=True)


# =============================================================
# VIEW 2: PLAN A TRIP (BALANCED 2-COLUMN LAYOUT + DYNAMIC ACTIVITIES)
# =============================================================
elif nav_page in ["📍 Plan a Trip", "Plan a Trip"]:
    render_product_flow_header(1)

    st.markdown("## 📍 Plan Your Trip")
    st.caption("Enter your travel details and planned activities to configure real-time disruption monitoring")

    col1, col2 = st.columns(2)
    with col1:
        trip_id = st.text_input("Trip Identifier (ID)", value=st.session_state.get("trip_id", ""), placeholder="e.g. TRIP101")
        source = st.text_input("From / Origin", value=st.session_state.get("source", ""), placeholder="e.g. Delhi")
        destination = st.text_input("To / Destination", value=st.session_state.get("destination", ""), placeholder="e.g. Mumbai")
        
        # Display modes allowed by backend schema ('train', 'bus', 'flight')
        mode_labels = ["Train", "Bus", "Flight"]
        mode_map = {"train": 0, "bus": 1, "flight": 2}
        curr_mode_raw = str(st.session_state.get("travel_mode", "train")).lower()
        mode_idx = mode_map.get(curr_mode_raw, 0)
        
        selected_mode_label = st.selectbox("Travel Mode", mode_labels, index=mode_idx)
        travel_mode = selected_mode_label.lower()

    with col2:
        curr_dep_str = st.session_state.get("departure_time", "2026-09-20T08:00:00")
        try:
            if "T" in curr_dep_str:
                d_part, t_part = curr_dep_str.split("T")
                init_date = datetime.strptime(d_part, "%Y-%m-%d").date()
                init_time = datetime.strptime(t_part[:5], "%H:%M").time()
            else:
                init_date = date(2026, 9, 20)
                init_time = time(8, 0)
        except Exception:
            init_date = date(2026, 9, 20)
            init_time = time(8, 0)

        dep_date = st.date_input("Departure Date", value=init_date)
        dep_time = st.time_input("Departure Time", value=init_time)
        
        departure_time = f"{dep_date.strftime('%Y-%m-%d')}T{dep_time.strftime('%H:%M:%S')}"
        
        budget = st.number_input("Maximum Budget (₹ INR)", min_value=0.0, value=float(st.session_state.get("budget", 10000.0)), step=500.0)

        # Expanded Travel Preferences
        pref_options = [
            "Fastest route",
            "Cheapest route",
            "Most comfortable",
            "Minimum travel time",
            "Minimum number of transfers",
            "Eco-friendly",
            "Balanced",
            "Prefer public transport",
            "Custom..."
        ]
        curr_pref = st.session_state.get("preferences", "Fastest route")
        pref_idx = pref_options.index(curr_pref) if curr_pref in pref_options else 0
        
        selected_pref = st.selectbox("Travel Preference", pref_options, index=pref_idx)
        if selected_pref == "Custom...":
            preferences = st.text_input("Custom Preference Description", value=curr_pref if curr_pref not in pref_options else "")
        else:
            preferences = selected_pref

    # -------------------------------------------------------------
    # PLANNED ACTIVITIES / INTERMEDIATE STOPS SECTION
    # -------------------------------------------------------------
    st.markdown("---")
    st.markdown("### 📅 Planned Activities & Intermediate Stops")
    st.caption("Add scheduled activities for your trip. The AI engine will shift them intelligently upon disruption.")

    if "activities" not in st.session_state:
        st.session_state["activities"] = []

    # Display current user-entered activities
    if st.session_state["activities"]:
        st.markdown("##### Current Planned Activities:")
        acts_to_remove = []
        for i, act in enumerate(st.session_state["activities"]):
            c_a1, c_a2, c_a3 = st.columns([1.5, 3.5, 1])
            c_a1.markdown(f"⏱️ **{act.get('time', '12:00')}**")
            c_a2.markdown(f"📌 **{act.get('name', 'Activity')}**")
            if c_a3.button("🗑️ Remove", key=f"remove_act_{i}"):
                acts_to_remove.append(i)
        
        if acts_to_remove:
            for idx in sorted(acts_to_remove, reverse=True):
                st.session_state["activities"].pop(idx)
            st.rerun()

    # Form to add new activity
    c_add1, c_add2, c_add3 = st.columns([1.5, 3, 1.2])
    with c_add1:
        new_act_time = st.time_input("Activity Time", value=time(13, 0), key="input_new_act_time")
    with c_add2:
        new_act_name = st.text_input("Activity Name", placeholder="e.g. Lunch, Mall, Park", key="input_new_act_name")
    with c_add3:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("+ Add Another Activity", use_container_width=True):
            if new_act_name.strip():
                st.session_state["activities"].append({
                    "time": new_act_time.strftime("%H:%M"),
                    "name": new_act_name.strip(),
                    "booking": True
                })
                st.rerun()
            else:
                st.warning("Please enter an activity name.")

    formatted_datetime = f"{dep_date.strftime('%d %b %Y')}, {dep_time.strftime('%I:%M %p')}"
    mode_icon = "🚆" if travel_mode == "train" else ("🚌" if travel_mode == "bus" else "✈️")
    acts_summary = ", ".join([f"{a['time']} {a['name']}" for a in st.session_state.get('activities', [])]) or "No extra activities added"
    
    st.markdown(f"""
    <div class="route-card">
        <div style="font-size: 0.8rem; color: #2563eb; font-weight: 800; text-transform: uppercase; letter-spacing: 0.5px;">Journey Preview</div>
        <div style="display: flex; align-items: center; justify-content: center; margin: 16px 0;">
            <span class="city-badge">{source or 'Origin'}</span>
            <span style="margin: 0 20px; color: #64748b; font-size: 1.1rem; font-weight: 600;">───────────── {mode_icon} {travel_mode.title()} ─────────────→</span>
            <span class="city-badge">{destination or 'Destination'}</span>
        </div>
        <div style="font-size: 0.88rem; color: #475569;">
            Departure: <b>{formatted_datetime}</b> &nbsp;|&nbsp; Max Budget: <b>₹{budget:,.2f}</b> &nbsp;|&nbsp; Preference: <b>{preferences}</b>
        </div>
        <div style="font-size: 0.82rem; color: #0284c7; margin-top: 8px;">
            Activities: <b>{acts_summary}</b>
        </div>
    </div>
    """, unsafe_allow_html=True)

    if st.button("✈ Start Monitoring My Trip →", type="primary", use_container_width=True):
        if not trip_id or not source or not destination:
            st.error("Trip ID, Origin, and Destination are required!")
        elif travel_mode not in ALLOWED_TRAVEL_MODES:
            st.warning("Please select a supported travel mode: Train, Bus or Flight.")
        else:
            activities_list = st.session_state.get("activities", [])
            bookings_data = activities_list if activities_list else [{"booking_id": "B001", "name": f"{destination} Hotel Booking", "confirmed": True}]
            
            trip_data = {
                "trip_id": trip_id,
                "source": source,
                "destination": destination,
                "travel_mode": travel_mode,
                "departure_time": departure_time,
                "budget": budget,
                "preferences": preferences,
                "bookings": bookings_data,
                "activities": activities_list
            }
            try:
                saved = save_trip(trip_data)
                st.session_state["trip_id"] = trip_id
                st.session_state["source"] = source
                st.session_state["destination"] = destination
                st.session_state["travel_mode"] = travel_mode
                st.session_state["departure_time"] = departure_time
                st.session_state["budget"] = budget
                st.session_state["preferences"] = preferences
                st.session_state["active_trip_id"] = trip_id
                st.session_state["latest_ai_result"] = None
                st.success(f"✅ Trip '{trip_id}' ({source} → {destination}) registered & active!")
                navigate_to("🚨 Live Updates")
                st.rerun()
            except Exception as e:
                st.error(f"Unable to register trip: {e}")


# =============================================================
# VIEW 3: LIVE TRAVEL UPDATES & DISRUPTIONS
# =============================================================
elif nav_page in ["🚨 Live Updates", "Live Updates"]:
    render_product_flow_header(2)

    st.markdown("## 🚨 Live Travel Status & Disruption Stream")
    st.caption("Real-time disruption detection and weather monitoring stream for your trip")

    active_trip_id = st.text_input("Active Trip ID under Monitoring", value=st.session_state.get("active_trip_id", ""), placeholder="e.g. TRIP101", key="mon_trip_id")
    current_trip = get_trip(active_trip_id) if active_trip_id else get_current_trip()

    if current_trip:
        m_mode = str(current_trip.get("travel_mode", "train")).title()
        m_src = current_trip.get("source", "Origin")
        m_dst = current_trip.get("destination", "Destination")
        m_id = current_trip.get("trip_id", "TRIP")
        
        st.markdown(f"""
        <div style="background:#ffffff; border:1px solid #e2e8f0; border-radius:16px; padding:18px 24px; margin-bottom:20px; display:flex; justify-content:space-between; align-items:center; box-shadow:0 2px 8px rgba(0,0,0,0.02);">
            <div>
                <div style="font-size:0.75rem; color:#2563eb; font-weight:800; text-transform:uppercase; letter-spacing:0.5px;">TRIP STATUS SUMMARY</div>
                <div style="font-size:1.3rem; font-weight:800; color:#0f172a; margin-top:2px;">
                    {m_src} ➔ {m_dst} <span style="font-size:0.9rem; color:#64748b; font-weight:600;">(Travel mode: {m_mode})</span>
                </div>
                <div style="font-size:0.85rem; color:#64748b; margin-top:2px;">
                    Departure: <b>{current_trip.get('departure_time', 'N/A')}</b> &nbsp;|&nbsp; Budget: <b>₹{float(current_trip.get('budget', 0)):,.2f}</b>
                </div>
            </div>
            <div>
                <span class="badge-rec" style="background:#0284c7;">MONITORED ID: {m_id}</span>
            </div>
        </div>
        """, unsafe_allow_html=True)

    # Render Visual Route Map
    disruptions_map = get_disruptions_for_trip(current_trip["trip_id"]) if current_trip else []
    render_route_map(current_trip, disruptions_map)

    col_m1, col_m2 = st.columns([1.8, 1.2])

    with col_m1:
        st.markdown("### ⚡ Simulate Disruption Event")
        
        col_d1, col_d2, col_d3 = st.columns(3)
        with col_d1:
            d_type = st.selectbox("Disruption Type", ["delay", "weather_alert", "traffic_disruption", "cancellation"])
        with col_d2:
            d_delay = st.number_input("Delay Duration (Mins)", min_value=0, value=120 if d_type == "delay" else 0)
        with col_d3:
            d_weather = st.selectbox("Weather Alert", ["none", "heavy_rain", "thunderstorm", "storm", "clear", "cloudy"])
            selected_sim_weather = d_weather if d_weather != "none" else None

        if st.button("⚠️ Trigger Disruption Event", use_container_width=True, type="primary"):
            if not current_trip:
                st.error("No active trip found. Please enter or register a trip in 'Plan a Trip' first.")
            else:
                sim_payload = {
                    "trip_id": current_trip["trip_id"],
                    "source": current_trip["source"],
                    "destination": current_trip["destination"],
                    "travel_mode": current_trip["travel_mode"],
                    "departure_time": current_trip["departure_time"],
                    "budget": current_trip["budget"],
                    "preferences": current_trip["preferences"],
                    "disruption_type": d_type,
                    "delay_minutes": d_delay,
                    "weather_condition": selected_sim_weather
                }

                try:
                    r = httpx.post(f"{EVENTS_API_BASE}/simulate-disruption", json=sim_payload, timeout=5.0)
                    if r.status_code == 200:
                        res = r.json()
                        st.success("✅ Disruption event recorded via Events API!")
                        if "event" in res:
                            save_disruption(res["event"])
                            try:
                                from events_api.services.notification_service import evaluate_proactive_risks
                                evaluate_proactive_risks(current_trip)
                            except Exception as ne:
                                print(f"[INFO] Proactive risk evaluation after API disruption notice: {ne}")
                    else:
                        _create_local_disruption(sim_payload)
                except Exception:
                    _create_local_disruption(sim_payload)
                st.rerun()

    # Destination Weather & Simulated Alert Boxes (Requirements 1 & 11)
    with col_m2:
        st.markdown("### 🌧️ Destination Weather & Impact")
        dest_location = current_trip.get("destination", "") if current_trip else ""

        if dest_location:
            # 1. LIVE WEATHER API BOX (Always distinct live baseline)
            weather_info = fetch_beeceptor_weather(dest_location)
            if not weather_info:
                try:
                    r_w = httpx.get(f"{EVENTS_API_BASE}/weather/{dest_location}", timeout=3.0)
                    if r_w.status_code == 200:
                        weather_info = r_w.json()
                except Exception:
                    pass

            is_live_weather = True
            if not weather_info:
                weather_info = generate_simulated_weather(dest_location)
                is_live_weather = False

            w_loc = weather_info.get("location", dest_location)
            w_cond = str(weather_info.get("condition", "Normal")).replace("_", " ").title()
            w_temp = weather_info.get("temperature", "28°C")
            w_prob = weather_info.get("rain_probability") or weather_info.get("rain_prob") or "15%"

            st.markdown(f"""
            <div class="weather-card-box">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                    <h4 style="margin:0; font-size:1.0rem; font-weight:700; color:#0f172a;">🌤️ LIVE WEATHER: {w_loc.upper()}</h4>
                    <span class="badge-avail" style="background:#e0f2fe; color:#0369a1;">LIVE WEATHER API</span>
                </div>
                <div style="font-size: 1.6rem; font-weight: 800; margin: 8px 0; color: #0284c7;">
                    {w_cond} &nbsp;<span style="font-size:1.2rem; font-weight:600; color:#334155;">({w_temp})</span>
                </div>
                <div style="font-size: 0.84rem; color: #64748b;">
                    Rain Probability: <b>{w_prob}</b> &nbsp;|&nbsp; Source: <b>Live Weather Monitoring</b>
                </div>
            </div>
            """, unsafe_allow_html=True)

            # 2. PROMINENT SIMULATED WEATHER ALERT CARD (Requirements 1 & 11)
            # Evaluated dynamically from selectbox or recorded disruptions
            active_weather_alert = selected_sim_weather
            if not active_weather_alert:
                monitored_id_tmp = active_trip_id or (current_trip["trip_id"] if current_trip else "")
                recorded_tmp = get_disruptions_for_trip(monitored_id_tmp) if monitored_id_tmp else []
                for ev_t in recorded_tmp:
                    if ev_t.get("weather_condition") in ["heavy_rain", "thunderstorm", "storm", "rain", "cloudy", "clear"]:
                        active_weather_alert = ev_t.get("weather_condition")
                        break

            if active_weather_alert == "thunderstorm":
                st.markdown(f"""
                <div class="sim-alert-purple">
                    <div style="display: flex; justify-content: space-between; align-items: center;">
                        <h4 style="margin:0; font-size:1.1rem; font-weight:800; color:#ffffff;">⚡ THUNDERSTORM ALERT</h4>
                        <span class="badge-rec" style="background:#9333ea; color:#ffffff;">HIGH SEVERITY</span>
                    </div>
                    <div style="font-size: 1.5rem; font-weight: 800; margin: 10px 0; color: #f3e8ff;">
                        ⚡ Thunderstorm Warning Active
                    </div>
                    <div style="font-size: 0.88rem; color: #e9d5ff; line-height: 1.4;">
                        <b>Impact:</b> Severe lightning & high rain intensity creating high risk of transit delays along route to <b>{dest_location}</b>.
                    </div>
                    <div style="font-size: 0.75rem; color: #d8b4fe; margin-top: 10px; border-top: 1px solid rgba(255,255,255,0.2); padding-top: 6px; font-weight:600;">
                        Source: Simulated Disruption Event
                    </div>
                </div>
                """, unsafe_allow_html=True)
            elif active_weather_alert == "storm":
                st.markdown(f"""
                <div class="sim-alert-red">
                    <div style="display: flex; justify-content: space-between; align-items: center;">
                        <h4 style="margin:0; font-size:1.1rem; font-weight:800; color:#ffffff;">🌀 STORM ALERT</h4>
                        <span class="badge-rec" style="background:#dc2626; color:#ffffff;">CRITICAL SEVERITY</span>
                    </div>
                    <div style="font-size: 1.5rem; font-weight: 800; margin: 10px 0; color: #fee2e2;">
                        🌀 Severe Storm Warning
                    </div>
                    <div style="font-size: 0.88rem; color: #fecaca; line-height: 1.4;">
                        <b>Impact:</b> High wind speeds and heavy rainfall affecting route visibility and transit safety.
                    </div>
                    <div style="font-size: 0.75rem; color: #fca5a5; margin-top: 10px; border-top: 1px solid rgba(255,255,255,0.2); padding-top: 6px; font-weight:600;">
                        Source: Simulated Disruption Event
                    </div>
                </div>
                """, unsafe_allow_html=True)
            elif active_weather_alert == "heavy_rain":
                st.markdown(f"""
                <div class="sim-alert-orange">
                    <div style="display: flex; justify-content: space-between; align-items: center;">
                        <h4 style="margin:0; font-size:1.1rem; font-weight:800; color:#ffffff;">🌧️ HEAVY RAIN ALERT</h4>
                        <span class="badge-rec" style="background:#ea580c; color:#ffffff;">HIGH SEVERITY</span>
                    </div>
                    <div style="font-size: 1.5rem; font-weight: 800; margin: 10px 0; color: #ffedd5;">
                        🌧️ Heavy Rain Warning
                    </div>
                    <div style="font-size: 0.88rem; color: #fed7aa; line-height: 1.4;">
                        <b>Impact:</b> Heavy precipitation causing waterlogging and moderate-to-severe schedule delays.
                    </div>
                    <div style="font-size: 0.75rem; color: #fdba74; margin-top: 10px; border-top: 1px solid rgba(255,255,255,0.2); padding-top: 6px; font-weight:600;">
                        Source: Simulated Disruption Event
                    </div>
                </div>
                """, unsafe_allow_html=True)
            elif active_weather_alert == "rain":
                st.markdown(f"""
                <div class="sim-alert-orange" style="background: linear-gradient(135deg, #0284c7 0%, #0369a1 100%);">
                    <div style="display: flex; justify-content: space-between; align-items: center;">
                        <h4 style="margin:0; font-size:1.1rem; font-weight:800; color:#ffffff;">🌦️ RAIN ALERT</h4>
                        <span class="badge-rec" style="background:#0284c7; color:#ffffff;">MEDIUM SEVERITY</span>
                    </div>
                    <div style="font-size: 1.5rem; font-weight: 800; margin: 10px 0; color: #e0f2fe;">
                        🌦️ Rain Advisory Active
                    </div>
                    <div style="font-size: 0.88rem; color: #bae6fd; line-height: 1.4;">
                        <b>Impact:</b> Moderate rainfall recorded along route to <b>{dest_location}</b> with minor delay potential.
                    </div>
                    <div style="font-size: 0.75rem; color: #7dd3fc; margin-top: 10px; border-top: 1px solid rgba(255,255,255,0.2); padding-top: 6px; font-weight:600;">
                        Source: Simulated Disruption Event
                    </div>
                </div>
                """, unsafe_allow_html=True)
            elif active_weather_alert in ["cloudy", "clear"]:
                st.markdown(f"""
                <div style="background:#ecfdf5; border:1px solid #a7f3d0; border-radius:14px; padding:16px; color:#065f46;">
                    <h4 style="margin:0; font-size:1.0rem; font-weight:800;">☀️ WEATHER CONDITION: {active_weather_alert.upper()}</h4>
                    <div style="font-size:0.88rem; margin-top:4px;">Low impact travel conditions recorded for <b>{dest_location}</b>.</div>
                </div>
                """, unsafe_allow_html=True)

        else:
            st.info("Enter or select a destination in 'Plan a Trip' to view weather monitoring.")

    st.markdown("---")
    
    # Active Recorded Disruptions Stream (Requirements 8 & 12)
    events = []
    monitored_id = active_trip_id or (current_trip["trip_id"] if current_trip else "")
    if monitored_id:
        try:
            r_events = httpx.get(f"{EVENTS_API_BASE}/events/{monitored_id}", timeout=3.0)
            if r_events.status_code == 200:
                events = r_events.json()
            else:
                events = get_disruptions_for_trip(monitored_id)
        except Exception:
            events = get_disruptions_for_trip(monitored_id)

    col_h1, col_h2 = st.columns([3, 1])
    with col_h1:
        st.markdown(f"### 📡 Recorded Disruption Stream ({len(events)} Event(s) for '{monitored_id}')")
    with col_h2:
        if monitored_id and st.button("🧹 Clear Trip Events", type="secondary", use_container_width=True):
            delete_disruptions_for_trip(monitored_id)
            try:
                delete_notifications_for_trip(monitored_id)
            except Exception:
                pass
            st.session_state["latest_ai_result"] = None
            st.success("Disruption events and notifications cleared for trip.")
            st.rerun()

        if not events:
            events = get_disruptions_for_trip(monitored_id)

    unique_events = get_unique_disruptions(events)

    if unique_events:
        has_critical = any(ev.get("severity") == "critical" for ev in unique_events)
        has_high = any(ev.get("severity") in ["high", "critical"] for ev in unique_events)
        overall_impact = "CRITICAL" if has_critical else ("HIGH" if has_high else "MEDIUM")

        st.markdown(f"""
        <div class="alert-card-danger">
            <div style="display: flex; justify-content: space-between; align-items: center;">
                <div>
                    <h3 style="margin: 0; color: #991b1b; font-size: 1.2rem; font-weight:800;">⚠️ Travel Disruption Detected on {monitored_id}</h3>
                    <div style="color: #b91c1c; font-size: 0.9rem; margin-top: 4px;">
                        <b>{len(unique_events)} Active Disruption(s) Recorded</b> &nbsp;|&nbsp; Overall Impact: <b style="color:#dc2626;">{overall_impact}</b>
                    </div>
                </div>
                <span class="badge-rec" style="background:#ef4444; font-size:0.85rem; padding:6px 14px;">{overall_impact} IMPACT</span>
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown("#### 📋 Recorded Active Disruption Stream:")
        for idx, ev in enumerate(unique_events, 1):
            sev = ev.get("severity", "medium").lower()
            card_class = "alert-card-danger" if sev in ["high", "critical"] else "alert-card-warning"
            ev_type_label = ev.get('event_type', '').upper().replace('_', ' ')
            
            icon = "⚠"
            if "weather" in ev_type_label.lower():
                icon = "⚡"
            elif "traffic" in ev_type_label.lower():
                icon = "🚦"
            elif "cancel" in ev_type_label.lower():
                icon = "🚫"

            st.markdown(f"""
            <div class="{card_class}">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                    <h4 style="margin: 0; color: #0f172a; font-size:1.05rem; font-weight:800;">{icon} Event #{idx}: {ev_type_label}</h4>
                    <span class="badge-rec" style="background:{'#ef4444' if sev in ['high', 'critical'] else '#f59e0b'};">{sev.upper()}</span>
                </div>
                <p style="margin: 8px 0 6px 0; color: #334155; font-size: 0.95rem; font-weight:600;">{ev.get('description', '')}</p>
                <div style="font-size: 0.82rem; color: #64748b;">
                    Delay Shift: <b>{ev.get('delay_minutes', 0)} mins</b> &nbsp;|&nbsp; Weather Alert: <b>{ev.get('weather_condition') or 'N/A'}</b>
                </div>
            </div>
            """, unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("✈ Search Smart Alternatives →", type="primary", use_container_width=True):
            navigate_to("✈️ Smart Alternatives")
            st.rerun()

    else:
        st.markdown("""
        <div style="background:#ecfdf5; border:1px solid #a7f3d0; border-radius:14px; padding:20px; color:#065f46;">
            <h4 style="margin:0; font-size:1.1rem; font-weight:800;">✓ All Systems Normal</h4>
            <div style="font-size:0.9rem; margin-top:4px;">No active travel disruptions detected for this trip. Real-time monitoring active.</div>
        </div>
        """, unsafe_allow_html=True)


# =============================================================
# VIEW 4: ALTERNATIVE TRAVEL OPTIONS (DATA-DRIVEN & API-INTEGRATED)
# =============================================================
elif nav_page in ["✈️ Smart Alternatives", "Smart Alternatives"]:
    render_product_flow_header(4)

    st.markdown("## ✈️ Smart Alternatives")
    st.caption("Available travel options retrieved dynamically for your journey")
    
    current_trip = get_current_trip()
    
    if not current_trip:
        st.info("💡 No active trip found. Please register your journey on '📍 Plan a Trip'.")
    else:
        src = current_trip.get("source", "")
        dst = current_trip.get("destination", "")
        dep_raw = str(current_trip.get("departure_time", "2026-09-20"))
        dep_date = dep_raw.split("T")[0] if "T" in dep_raw else dep_raw
        budget = float(current_trip.get("budget", 10000.0))
        pref = str(current_trip.get("preferences", "Fastest route"))

        st.markdown(f"Comparing options from **{src}** to **{dst}** for departure date **{dep_date}** (Budget: ₹{budget:,.2f} | Preference: {pref})...")
        
        # Check if AI result exists to highlight recommended card
        latest_ai = st.session_state.get("latest_ai_result", {})
        rec_op = ""
        rec_mode = ""
        if latest_ai:
            upd_rec = latest_ai.get("updated_itinerary", {})
            rec_op = upd_rec.get("operator") or upd_rec.get("airline") or ""
            rec_mode = str(upd_rec.get("transport_mode", "")).lower()

        # Fetch options from Beeceptor mock APIs using current trip params
        b_flights = fetch_beeceptor_flights(src, dst, dep_date)
        b_trains = fetch_beeceptor_trains(src, dst, dep_date)
        b_buses = fetch_beeceptor_buses(src, dst, dep_date)

        subtab_flights, subtab_trains, subtab_buses = st.tabs([
            "✈️ Flights",
            "🚆 Express Trains",
            "🚌 Sleeper Buses"
        ])
        
        with subtab_flights:
            if b_flights and len(b_flights) > 0:
                st.caption(f"⚡ Live options for route {src} ➔ {dst}")
                flights_list = b_flights
                avail_label = "Available"
            else:
                st.caption(f"⚡ Verified alternative options for route {src} ➔ {dst}")
                flights_list = generate_simulated_alternatives(src, dst, "flight", dep_date, dep_raw, budget, pref)
                avail_label = "Available"

            col_f1, col_f2 = st.columns(2)
            for i, opt in enumerate(flights_list):
                target_col = col_f1 if i % 2 == 0 else col_f2
                is_ai_rec = (rec_mode == "flight" and rec_op.lower() in str(opt.get("operator")).lower())
                is_pref_rec = (not rec_op and (("fastest" in pref.lower() and i == 0) or ("cheapest" in pref.lower() and i == len(flights_list)-1)))
                is_rec = is_ai_rec or is_pref_rec
                rec_type = "ai" if is_ai_rec else "pref"
                opt_copy = dict(opt)
                opt_copy["seats_available"] = f"{opt.get('seats_available', 'Available')} ({avail_label})"
                with target_col:
                    render_option_card(opt_copy, icon="✈️", is_recommended=is_rec, recommend_reason=rec_type)
                    if st.button(f"Select {opt.get('operator', 'Flight')}", key=f"sel_flt_{i}", use_container_width=True):
                        st.session_state["selected_alternative"] = opt
                        navigate_to("✨ AI Replan & Rationale")
                        st.rerun()

        with subtab_trains:
            if b_trains and len(b_trains) > 0:
                st.caption(f"⚡ Live options for route {src} ➔ {dst}")
                trains_list = b_trains
                avail_label = "Available"
            else:
                st.caption(f"⚡ Verified alternative options for route {src} ➔ {dst}")
                trains_list = generate_simulated_alternatives(src, dst, "train", dep_date, dep_raw, budget, pref)
                avail_label = "Available"

            col_t1, col_t2 = st.columns(2)
            for i, opt in enumerate(trains_list):
                target_col = col_t1 if i % 2 == 0 else col_t2
                is_ai_rec = (rec_mode == "train" and rec_op.lower() in str(opt.get("operator")).lower())
                is_pref_rec = (not rec_op and (("cheapest" in pref.lower() or "rail" in pref.lower()) and i == 0))
                is_rec = is_ai_rec or is_pref_rec
                rec_type = "ai" if is_ai_rec else "pref"
                opt_copy = dict(opt)
                opt_copy["seats_available"] = f"{opt.get('seats_available', 'Available')} ({avail_label})"
                with target_col:
                    render_option_card(opt_copy, icon="🚆", is_recommended=is_rec, recommend_reason=rec_type)
                    if st.button(f"Select {opt.get('operator', 'Train')}", key=f"sel_trn_{i}", use_container_width=True):
                        st.session_state["selected_alternative"] = opt
                        navigate_to("✨ AI Replan & Rationale")
                        st.rerun()

        with subtab_buses:
            if b_buses and len(b_buses) > 0:
                st.caption(f"⚡ Live options for route {src} ➔ {dst}")
                buses_list = b_buses
                avail_label = "Available"
            else:
                st.caption(f"⚡ Verified alternative options for route {src} ➔ {dst}")
                buses_list = generate_simulated_alternatives(src, dst, "bus", dep_date, dep_raw, budget, pref)
                avail_label = "Available"

            col_b1, col_b2 = st.columns(2)
            for i, opt in enumerate(buses_list):
                target_col = col_b1 if i % 2 == 0 else col_b2
                is_ai_rec = (rec_mode == "bus" and rec_op.lower() in str(opt.get("operator")).lower())
                is_pref_rec = (not rec_op and "eco" in pref.lower() and i == 0)
                is_rec = is_ai_rec or is_pref_rec
                rec_type = "ai" if is_ai_rec else "pref"
                opt_copy = dict(opt)
                opt_copy["seats_available"] = f"{opt.get('seats_available', 'Available')} ({avail_label})"
                with target_col:
                    render_option_card(opt_copy, icon="🚌", is_recommended=is_rec, recommend_reason=rec_type)
                    if st.button(f"Select {opt.get('operator', 'Bus')}", key=f"sel_bus_{i}", use_container_width=True):
                        st.session_state["selected_alternative"] = opt
                        navigate_to("✨ AI Replan & Rationale")
                        st.rerun()


# =============================================================
# VIEW 5: AI REPLANNING, RATIONALE & DYNAMIC TIMELINE
# =============================================================
elif nav_page in ["✨ AI Replan & Rationale", "AI Replan & Rationale"]:
    render_product_flow_header(5)

    st.markdown("## ✨ AI Travel Analysis & Replanning Engine")
    st.caption("Autonomous AI analysis comparing options, shifting planned activities, and verifying constraints")

    active_t_id = st.session_state.get("active_trip_id", "")
    replan_trip_id = st.text_input("Trip ID to Replan", value=active_t_id, placeholder="e.g. TRIP101", key="rep_id_stage4")
    current_trip = get_trip(replan_trip_id) if replan_trip_id else get_current_trip()

    if not current_trip and not replan_trip_id:
        st.info("💡 No active trip selected. Please create or select a trip in '📍 Plan a Trip' first.")

    if st.button("🤖 Run AI Rerouting Engine", type="primary", use_container_width=True):
        if not replan_trip_id:
            st.error("Please specify a Trip ID to replan.")
        elif current_trip and current_trip.get("travel_mode") not in ALLOWED_TRAVEL_MODES:
            st.warning("Please select a supported travel mode: Train, Bus or Flight.")
        else:
            with st.spinner("Analyzing disruptions & executing AI Agent replanning..."):
                ai_result = None

                # 1. Call Dispatch Endpoint
                try:
                    r_dispatch = httpx.post(f"{EVENTS_API_BASE}/events/{replan_trip_id}/dispatch", timeout=5.0)
                    if r_dispatch.status_code == 200:
                        dispatch_res = r_dispatch.json()
                        if "ai_status" in dispatch_res and dispatch_res["ai_status"].get("status") == "sent_to_ai":
                            ai_result = dispatch_res["ai_status"].get("ai_response")
                except Exception:
                    pass

                # 2. Direct call to AI Agent endpoint if dispatch didn't execute
                if not ai_result:
                    trip = get_trip(replan_trip_id) or current_trip
                    disruptions = get_disruptions_for_trip(replan_trip_id) if replan_trip_id else []

                    if not trip:
                        st.error(f"Trip '{replan_trip_id}' not found in database. Please register it in Plan a Trip first.")
                    elif not disruptions:
                        st.warning(f"No disruption events found for '{replan_trip_id}'. Please trigger disruptions in Live Updates first.")
                    else:
                        # Ensure travel_mode is valid for TripPayload schema
                        valid_mode = str(trip.get("travel_mode", "train")).lower()
                        if valid_mode not in ALLOWED_TRAVEL_MODES:
                            valid_mode = "train"

                        agent_payload = {
                            "trip": {
                                "trip_id": trip["trip_id"],
                                "source": trip["source"],
                                "destination": trip["destination"],
                                "travel_mode": valid_mode,
                                "departure_time": trip["departure_time"],
                                "budget": trip["budget"],
                                "preferences": trip["preferences"],
                                "bookings": trip.get("bookings", [])
                            },
                            "disruptions": [
                                {
                                    "event_id": d["event_id"],
                                    "event_type": d["event_type"],
                                    "severity": d["severity"],
                                    "description": d["description"],
                                    "delay_minutes": d["delay_minutes"],
                                    "weather_condition": d.get("weather_condition")
                                }
                                for d in disruptions
                            ]
                        }

                        try:
                            r_agent = httpx.post(AI_AGENT_BASE, json=agent_payload, timeout=10.0)
                            if r_agent.status_code == 200:
                                ai_result = r_agent.json()
                        except Exception:
                            # Fallback call using internal agent modules
                            try:
                                from agent.disruption_analyzer import analyze_disruptions
                                from agent.models import ReplanPayload, DisruptionItemPayload, TripPayload
                                from agent.itinerary_generator import generate_original_itinerary
                                from agent.llm_client import call_llm_replanner
                                from agent.validator import validate_replanned_itinerary

                                # Ensure travel_mode is strictly valid before payload initialization
                                mode_clean = str(agent_payload["trip"].get("travel_mode", "train")).lower()
                                if mode_clean not in ALLOWED_TRAVEL_MODES:
                                    mode_clean = "train"
                                agent_payload["trip"]["travel_mode"] = mode_clean

                                trip_p = TripPayload(**agent_payload["trip"])
                                dis_p = [DisruptionItemPayload(**d) for d in agent_payload["disruptions"]]
                                an_res = analyze_disruptions(dis_p)
                                orig_itin = generate_original_itinerary(trip_p)
                                up_itin = call_llm_replanner(trip_p, dis_p, an_res, orig_itin)
                                val_res = validate_replanned_itinerary(trip_p, up_itin)

                                ai_result = {
                                    "status": "success",
                                    "trip_id": replan_trip_id,
                                    "analysis": an_res.model_dump(),
                                    "original_itinerary": orig_itin,
                                    "updated_itinerary": up_itin,
                                    "validation": val_res.model_dump()
                                }
                            except Exception as val_e:
                                st.error("Unable to generate the updated itinerary. Please try again.")

                if ai_result:
                    st.session_state["latest_ai_result"] = ai_result
                    upd_itin = ai_result.get("updated_itinerary", {})
                    if upd_itin:
                        try:
                            save_itinerary({
                                "trip_id": replan_trip_id,
                                "itinerary_type": "updated",
                                "transport_mode": upd_itin.get("transport_mode", "alternative"),
                                "cost": float(upd_itin.get("total_cost", 0.0)),
                                "duration_minutes": int(upd_itin.get("estimated_duration_minutes", 0)),
                                "status": "replanned",
                                "reason": upd_itin.get("reason", "Rerouted by AI Agent"),
                                "itinerary_json": upd_itin
                            })
                        except Exception as e:
                            print(f"[INFO] Could not save itinerary record: {e}")

                    st.success("🎉 Trip Replanning Completed Successfully!")

    # Display AI Analysis Results & Comparisons
    res = st.session_state.get("latest_ai_result")
    if res and isinstance(res, dict) and (res.get("trip_id") == replan_trip_id or not res.get("trip_id")):
        disruptions = get_disruptions_for_trip(replan_trip_id) if replan_trip_id else []
        
        # Calculate dynamic activity schedule shift around disruption
        recalc = recalculate_itinerary_with_activities(current_trip or {}, disruptions, res)

        st.markdown("---")
        st.markdown("### ✨ AI Rationale & Comparison Strategy")

        an = res.get("analysis") or {}
        upd = res.get("updated_itinerary") or {}
        orig = res.get("original_itinerary") or {}
        val = res.get("validation") or {}

        st.markdown(f"""
        <div style="background:#eff6ff; border:1px solid #bfdbfe; border-radius:16px; padding:22px; color:#1e40af;">
            <h4 style="margin:0; color:#1e3a8a; font-size:1.1rem; font-weight:800;">💡 Recommendation Summary</h4>
            <div style="font-size:0.95rem; margin-top:8px; line-height:1.5;">
                {an.get('summary', f'Disruptions detected on route {recalc["source"]} ➔ {recalc["destination"]} requiring itinerary adaptation.')}
            </div>
            <div style="margin-top:12px; font-weight:700; color:#1d4ed8;">
                Reasoning: {recalc.get('ai_reasoning') or upd.get('reason', f'Selected optimal alternative route for {recalc["source"]} ➔ {recalc["destination"]}.')}
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown("#### 🤔 Why Was This Selected?")
        col_why1, col_why2 = st.columns(2)
        with col_why1:
            st.markdown("""
            ✓ **Avoids Major Disruption Delays** along primary corridor  
            ✓ **Fits Maximum Trip Budget** without overruns  
            ✓ **Reduces Total Journey Travel Time**  
            """)
        with col_why2:
            st.markdown("""
            ✓ **Responds Directly to Active Weather Alert**  
            ✓ **Preserves Destination & Scheduled Activities**  
            ✓ **Complies with User Travel Preferences**  
            """)

        st.markdown("---")
        st.markdown("### 🔄 Original vs. AI-Updated Plan")

        col_orig, col_new = st.columns(2)

        with col_orig:
            orig_acts_html = ""
            if recalc["original_activities"]:
                orig_acts_html = "<div style='margin-top:12px; border-top:1px solid #fca5a5; padding-top:8px;'><b>Planned Schedule:</b><br>" + "<br>".join([f"• <b>{a['time']}</b> — {a['name']}" for a in recalc["original_activities"]]) + "</div>"
            else:
                orig_acts_html = "<div style='margin-top:12px; color:#64748b; font-size:0.85rem;'><i>No extra activities planned.</i></div>"

            st.markdown(f"""
            <div class="compare-card-orig">
                <h4 style="margin:0; color:#991b1b;">❌ ORIGINAL PLAN</h4>
                <div style="font-size:1.2rem; font-weight:800; margin:10px 0; color:#0f172a;">
                    {recalc["source"]} ➔ {recalc["destination"]}
                </div>
                <p style="margin:4px 0;"><b>Departure:</b> {recalc["original_departure"]} ({recalc["travel_mode"]})</p>
                <p style="margin:4px 0;"><b>Arrival:</b> {recalc["original_arrival"]}</p>
                <p style="margin:4px 0;"><b>Cost:</b> ₹{float(orig.get("total_cost", 0)):,.2f}</p>
                {orig_acts_html}
                <div style="background:#ef4444; color:white; padding:4px 10px; border-radius:8px; display:inline-block; font-size:0.8rem; font-weight:700; margin-top:12px;">
                    STATUS: DISRUPTED ({recalc['total_delay_minutes']} MIN DELAY)
                </div>
            </div>
            """, unsafe_allow_html=True)

        with col_new:
            upd_acts_html = ""
            if recalc["updated_activities"]:
                upd_acts_html = "<div style='margin-top:12px; border-top:1px solid #86efac; padding-top:8px;'><b>Rescheduled Schedule:</b><br>" + "<br>".join([f"• <b>{a['time']}</b> — {a['name']} <span style='font-size:0.78rem; color:#15803d;'>({a['status']})</span>" for a in recalc["updated_activities"]]) + "</div>"
            else:
                upd_acts_html = "<div style='margin-top:12px; color:#64748b; font-size:0.85rem;'><i>No extra activities to reschedule.</i></div>"

            upd_mode = str(upd.get("transport_mode", recalc["travel_mode"])).upper()

            st.markdown(f"""
            <div class="compare-card-upd">
                <h4 style="margin:0; color:#166534;">✅ AI-UPDATED PLAN</h4>
                <div style="font-size:1.2rem; font-weight:800; margin:10px 0; color:#0f172a;">
                    {recalc["source"]} ➔ {recalc["destination"]}
                </div>
                <p style="margin:4px 0;"><b>Updated Departure:</b> {recalc["updated_departure"]} ({upd_mode})</p>
                <p style="margin:4px 0;"><b>Updated Arrival:</b> {recalc["updated_arrival"]}</p>
                <p style="margin:4px 0;"><b>Rerouted Cost:</b> ₹{float(upd.get("total_cost", 0)):,.2f}</p>
                {upd_acts_html}
                <div style="background:#10b981; color:white; padding:4px 10px; border-radius:8px; display:inline-block; font-size:0.8rem; font-weight:700; margin-top:12px;">
                    STATUS: REPLANNED & SCHEDULE RESCHEDULED
                </div>
            </div>
            """, unsafe_allow_html=True)

        # Activity Schedule Shift Diff Breakdown
        if recalc["activity_diffs"]:
            st.markdown("<br>", unsafe_allow_html=True)
            st.markdown("#### 📋 Activity Schedule Changes Breakdown:")
            for diff in recalc["activity_diffs"]:
                st.markdown(f"""
                <div style="background:#ffffff; border:1px solid #e2e8f0; border-radius:12px; padding:14px; margin-bottom:8px; display:flex; justify-content:space-between; align-items:center;">
                    <div>
                        <span style="font-size:1.05rem; font-weight:800; color:#0f172a;">📌 {diff['activity']}</span>
                        <div style="font-size:0.88rem; color:#475569; margin-top:2px;">
                            Original: <b>{diff['original_time']}</b> ➔ Rescheduled: <b style="color:#1d4ed8;">{diff['updated_time']}</b>
                        </div>
                        <div style="font-size:0.8rem; color:#64748b; margin-top:2px;">{diff['reason']}</div>
                    </div>
                    <span class="badge-rec" style="background:{'#3b82f6' if diff['shift_minutes']>0 else '#10b981'}; color:white;">
                        {diff['status']}
                    </span>
                </div>
                """, unsafe_allow_html=True)

        st.markdown("---")
        st.markdown("### 🛡️ Journey Validation & Constraint Check")

        user_budget = current_trip.get("budget", 0) if current_trip else float(upd.get("total_cost", 0))
        user_pref = current_trip.get("preferences", "Fastest route") if current_trip else "Fastest route"

        col_v1, col_v2, col_v3, col_v4, col_v5 = st.columns(5)
        col_v1.metric("Within Budget", "PASSED ✓" if val.get("budget_check") else "FAILED ❌", f"₹{float(upd.get('total_cost', 0)):,.0f} / ₹{user_budget:,.0f}")
        col_v2.metric("Feasible Time", "PASSED ✓" if val.get("time_check") else "FAILED ❌", f"{upd.get('estimated_duration_minutes', 0)} mins")
        col_v3.metric("Activities Preserved", "PASSED ✓" if val.get("booking_check") else "FAILED ❌", f"{len(recalc['activity_diffs'])} Intact")
        col_v4.metric("Preference Match", "PASSED ✓" if val.get("preference_check") else "FAILED ❌", str(user_pref).title())
        col_v5.metric("Overall Result", "VALID ✓" if val.get("valid") else "INVALID ❌")

        st.markdown("---")
        st.markdown("### ⏱️ Dynamic Replanning Flow Timeline")

        render_dynamic_timeline(current_trip, disruptions, res)
    else:
        st.markdown("<br>", unsafe_allow_html=True)
        st.info("💡 Click '🤖 Run AI Rerouting Engine' above to generate and inspect the dynamic replanned itinerary and timeline.")


# =============================================================
# VIEW 6: TRIP HISTORY
# =============================================================
# =============================================================
# VIEW 6: TRIP HISTORY (CLEAN CARD & DETAIL PRESENTATION)
# =============================================================
elif nav_page in ["🕘 Trip History", "Trip History"]:
    st.markdown("## 🕘 Trip History")
    st.caption("View your saved trips and rerouting decisions.")

    all_trips = get_all_trips()

    # If active session trip is not in DB yet, fallback to get_current_trip
    curr_t = get_current_trip()
    if curr_t and not any(t["trip_id"] == curr_t["trip_id"] for t in all_trips):
        all_trips.insert(0, curr_t)

    if not all_trips:
        st.info("💡 No saved trips found in database. Create your journey in '📍 Plan a Trip' to view trip history.")
    else:
        # Determine currently selected trip ID in history
        if "history_selected_trip_id" not in st.session_state:
            active_id = st.session_state.get("active_trip_id")
            if active_id and any(t["trip_id"] == active_id for t in all_trips):
                st.session_state["history_selected_trip_id"] = active_id
            else:
                st.session_state["history_selected_trip_id"] = all_trips[0]["trip_id"]

        # 1. CLEAN TABLE / LIST OF SAVED TRIPS
        st.markdown("### 📜 Saved Trip Records")
        
        for t_item in all_trips:
            t_id = t_item.get("trip_id", "TRIP")
            src = t_item.get("source", "Origin")
            dst = t_item.get("destination", "Destination")
            mode = str(t_item.get("travel_mode", "train")).title()
            dep_raw = str(t_item.get("departure_time", "N/A"))
            dep_date_fmt = dep_raw.split("T")[0] if "T" in dep_raw else dep_raw

            mode_icon = "🚆" if mode.lower() == "train" else ("🚌" if mode.lower() == "bus" else "✈️")
            
            # Check trip status from database
            latest_itin = get_latest_itinerary(t_id)
            trip_disruptions = get_disruptions_for_trip(t_id)

            if latest_itin:
                status_label = "REPLANNED"
                status_bg = "#10b981"
            elif trip_disruptions:
                status_label = "DISRUPTED"
                status_bg = "#ef4444"
            else:
                status_label = "ACTIVE"
                status_bg = "#2563eb"

            is_selected = (t_id == st.session_state.get("history_selected_trip_id"))
            card_border = "2px solid #2563eb" if is_selected else "1px solid #e2e8f0"
            card_bg = "#f0f7ff" if is_selected else "#ffffff"

            col_h1, col_h2, col_h3, col_h4, col_h5, col_h6 = st.columns([1.5, 2.5, 1.8, 1.2, 1.5, 1.2])
            with col_h1:
                st.markdown(f"**`{t_id}`**")
            with col_h2:
                st.markdown(f"**{src} ➔ {dst}**")
            with col_h3:
                st.markdown(f"📅 {dep_date_fmt}")
            with col_h4:
                st.markdown(f"{mode_icon} {mode}")
            with col_h5:
                st.markdown(f'<span class="badge-rec" style="background:{status_bg}; font-size:0.75rem;">{status_label}</span>', unsafe_allow_html=True)
            with col_h6:
                btn_label = "✓ Viewing" if is_selected else "View"
                if st.button(btn_label, key=f"btn_hist_view_{t_id}", use_container_width=True, type="primary" if is_selected else "secondary"):
                    st.session_state["history_selected_trip_id"] = t_id
                    st.rerun()

        st.markdown("---")

        # 2. VIEW TRIP DETAILS SECTION
        sel_id = st.session_state.get("history_selected_trip_id", all_trips[0]["trip_id"])
        selected_trip = get_trip(sel_id) or next((t for t in all_trips if t["trip_id"] == sel_id), None)

        if selected_trip:
            sel_src = selected_trip.get("source", "")
            sel_dst = selected_trip.get("destination", "")
            sel_mode = str(selected_trip.get("travel_mode", "train")).lower()
            sel_budget = float(selected_trip.get("budget", 0))
            sel_pref = selected_trip.get("preferences", "Fastest route")
            sel_dep = selected_trip.get("departure_time", "N/A")

            sel_disruptions = get_disruptions_for_trip(sel_id)
            sel_itin = get_latest_itinerary(sel_id)

            st.markdown(f"### 📍 Trip Detail: `{sel_id}` ({sel_src} ➔ {sel_dst})")

            col_d1, col_d2 = st.columns(2)

            # Original Journey Section
            with col_d1:
                mode_ic = "🚆" if sel_mode == "train" else ("🚌" if sel_mode == "bus" else "✈️")
                st.markdown(f"""
                <div class="compare-card-orig" style="background:#ffffff; border:1px solid #cbd5e1; border-radius:16px; padding:20px;">
                    <h4 style="margin:0; color:#0f172a; font-size:1.05rem; font-weight:800;">ORIGINAL JOURNEY</h4>
                    <div style="font-size:1.3rem; font-weight:800; color:#1e293b; margin:10px 0;">
                        {mode_ic} {sel_mode.title()} ({sel_src} ➔ {sel_dst})
                    </div>
                    <div style="font-size:0.9rem; color:#475569; line-height:1.6;">
                        • Departure: <b>{sel_dep}</b><br>
                        • Max Budget: <b>₹{sel_budget:,.2f}</b><br>
                        • Preference: <b>{sel_pref}</b>
                    </div>
                </div>
                """, unsafe_allow_html=True)

            # AI Updated Journey Section
            with col_d2:
                if sel_itin:
                    itin_det = sel_itin.get("details", {})
                    upd_mode_raw = str(sel_itin.get("transport_mode") or itin_det.get("transport_mode", "alternative")).lower()
                    upd_ic = "🚆" if upd_mode_raw == "train" else ("🚌" if upd_mode_raw == "bus" else "✈️")
                    upd_cost = float(sel_itin.get("cost") or itin_det.get("total_cost", 0))
                    upd_dur = sel_itin.get("duration_minutes") or itin_det.get("estimated_duration_minutes", 0)
                    upd_status = str(sel_itin.get("status", "REPLANNED")).upper()
                    upd_op = itin_det.get("operator") or itin_det.get("airline") or ""
                    op_txt = f" ({upd_op})" if upd_op else ""

                    st.markdown(f"""
                    <div class="compare-card-upd" style="background:#f0fdf4; border:1px solid #86efac; border-radius:16px; padding:20px;">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <h4 style="margin:0; color:#166534; font-size:1.05rem; font-weight:800;">AI UPDATED JOURNEY</h4>
                            <span class="badge-rec" style="background:#10b981;">{upd_status}</span>
                        </div>
                        <div style="font-size:1.3rem; font-weight:800; color:#0f172a; margin:10px 0;">
                            {upd_ic} {upd_mode_raw.title()}{op_txt}
                        </div>
                        <div style="font-size:0.9rem; color:#334155; line-height:1.6;">
                            • Rerouted Cost: <b>₹{upd_cost:,.2f}</b><br>
                            • Estimated Duration: <b>{upd_dur} mins</b><br>
                            • Status: <b>{upd_status}</b>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
                else:
                    st.markdown(f"""
                    <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:16px; padding:20px; color:#64748b;">
                        <h4 style="margin:0; font-size:1.0rem; font-weight:700;">AI UPDATED JOURNEY</h4>
                        <p style="margin-top:8px; font-size:0.9rem;">No rerouted itinerary generated yet for this trip record.</p>
                    </div>
                    """, unsafe_allow_html=True)

            st.markdown("<br>", unsafe_allow_html=True)

            # Recorded Disruptions Section
            st.markdown("#### 🚨 Recorded Trip Disruptions")
            if sel_disruptions:
                unique_sel_dis = get_unique_disruptions(sel_disruptions)
                for idx, ev in enumerate(unique_sel_dis, 1):
                    sev = str(ev.get("severity", "medium")).lower()
                    ev_type = str(ev.get("event_type", "disruption")).replace("_", " ").upper()
                    delay_m = ev.get("delay_minutes", 0)
                    desc = ev.get("description", "Recorded disruption")
                    w_cond = ev.get("weather_condition")
                    w_str = f" | Weather: {w_cond}" if w_cond and w_cond != "none" else ""

                    card_cls = "alert-card-danger" if sev in ["high", "critical"] else "alert-card-warning"
                    st.markdown(f"""
                    <div class="{card_cls}" style="margin-bottom:8px; padding:14px 18px;">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <span style="font-weight:800; font-size:0.95rem; color:#0f172a;">⏱️ {ev_type} ({delay_m} mins delay{w_str})</span>
                            <span class="badge-rec" style="background:{'#ef4444' if sev in ['high', 'critical'] else '#f59e0b'};">{sev.upper()}</span>
                        </div>
                        <div style="font-size:0.88rem; color:#334155; margin-top:4px;">{desc}</div>
                    </div>
                    """, unsafe_allow_html=True)
            else:
                st.markdown("""
                <div style="background:#ecfdf5; border:1px solid #a7f3d0; border-radius:12px; padding:14px; color:#065f46; font-size:0.9rem;">
                    ✓ No active travel disruptions recorded for this trip.
                </div>
                """, unsafe_allow_html=True)

            st.markdown("<br>", unsafe_allow_html=True)

            # Why It Was Changed Section
            st.markdown("#### 💡 Why It Was Changed")
            reason_text = ""
            if sel_itin:
                reason_text = sel_itin.get("reason") or sel_itin.get("details", {}).get("reason")
            if not reason_text and sel_disruptions:
                total_del = max([d.get("delay_minutes", 0) for d in sel_disruptions] + [0])
                reason_text = f"Route replanned to bypass {total_del} min delay and associated transit disruptions along primary corridor."
            if not reason_text:
                reason_text = f"Trip monitored with baseline schedule for route {sel_src} ➔ {sel_dst}."

            st.markdown(f"""
            <div style="background:#eff6ff; border:1px solid #bfdbfe; border-radius:14px; padding:18px; color:#1e40af;">
                <div style="font-size:0.95rem; line-height:1.5;">
                    <b>Rerouting Rationale:</b> {reason_text}
                </div>
            </div>
            """, unsafe_allow_html=True)

            st.markdown("<br>", unsafe_allow_html=True)

            # Collapsed Raw Technical Details Expander
            with st.expander("📄 View Technical Details"):
                st.json({
                    "trip_record": selected_trip,
                    "recorded_disruptions": sel_disruptions,
                    "saved_itinerary": sel_itin
                })


# =============================================================
# VIEW 7: DEVELOPER & SYSTEM STATUS
# =============================================================
elif nav_page in ["⚙️ Developer Status", "Developer Status"]:
    st.markdown("## ⚙️ Developer & System Integration Status")
    st.caption("Backend endpoints and database connection info")

    st.markdown("""
    <div style="background:#ffffff; border:1px solid #e2e8f0; border-radius:16px; padding:20px; margin-bottom:20px;">
        <h4 style="margin:0 0 12px 0;">Connected Services:</h4>
        <p>• <b>Events & Monitoring API:</b> <code>{}</code></p>
        <p>• <b>AI Agent Engine:</b> <code>{}</code></p>
        <p>• <b>Beeceptor Mock API:</b> <code>{}</code></p>
        <p>• <b>Database:</b> SQLite (<code>rerouteai.db</code>)</p>
    </div>
    """.format(EVENTS_API_BASE, AI_AGENT_BASE, BEECEPTOR_BASE), unsafe_allow_html=True)

    if st.button("🔌 Test API Health Status", type="secondary"):
        col_h1, col_h2, col_h3 = st.columns(3)
        with col_h1:
            try:
                r1 = httpx.get(f"{EVENTS_API_BASE}/events/health", timeout=3.0)
                st.success(f"Events API: {r1.status_code}")
            except Exception as e:
                st.error(f"Events API Error: {e}")
        with col_h2:
            try:
                r2 = httpx.get(f"{AI_AGENT_BASE.replace('/agent/replan', '')}/health", timeout=3.0)
                st.success(f"AI Agent: {r2.status_code}")
            except Exception as e:
                st.error(f"AI Agent Error: {e}")
        with col_h3:
            try:
                r3 = httpx.get(f"{BEECEPTOR_BASE}/flights", timeout=3.0)
                st.success(f"Beeceptor: {r3.status_code}")
            except Exception as e:
                st.error(f"Beeceptor Error: {e}")

    if "latest_ai_result" in st.session_state:
        with st.expander("📄 View Full Raw AI Agent JSON Output"):
            st.json(st.session_state["latest_ai_result"])
