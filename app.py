import streamlit as st
import httpx
import json
import os
import sys
from datetime import datetime

# Ensure root directory modules are importable
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from database.sqlite_db import (
    save_trip,
    get_trip,
    get_disruptions_for_trip,
    save_disruption,
    get_latest_itinerary
)

# API Endpoints
EVENTS_API_BASE = os.getenv("EVENTS_API_URL", "http://127.0.0.1:8000")
AI_AGENT_BASE = os.getenv("AI_AGENT_URL", "http://127.0.0.1:8001/agent/replan")

# Page Configuration
st.set_page_config(
    page_title="ReRouteAI - Smart Travel Replanning",
    page_icon="✈️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS for rich aesthetics and modern layout
st.markdown("""
<style>
    .main {
        background-color: #0f172a;
        color: #f8fafc;
    }
    .stApp {
        background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
    }
    .header-card {
        background: rgba(30, 41, 59, 0.7);
        backdrop-filter: blur(10px);
        border: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 16px;
        padding: 24px;
        margin-bottom: 24px;
        box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.3);
    }
    .disruption-card-high {
        background: rgba(225, 29, 72, 0.15);
        border-left: 5px solid #f43f5e;
        border-radius: 8px;
        padding: 16px;
        margin-bottom: 12px;
    }
    .disruption-card-medium {
        background: rgba(217, 119, 6, 0.15);
        border-left: 5px solid #f59e0b;
        border-radius: 8px;
        padding: 16px;
        margin-bottom: 12px;
    }
    .disruption-card-critical {
        background: rgba(147, 51, 234, 0.2);
        border-left: 5px solid #a855f7;
        border-radius: 8px;
        padding: 16px;
        margin-bottom: 12px;
    }
    .badge-high {
        background-color: #f43f5e;
        color: white;
        padding: 3px 8px;
        border-radius: 12px;
        font-size: 0.8rem;
        font-weight: bold;
    }
    .badge-medium {
        background-color: #f59e0b;
        color: white;
        padding: 3px 8px;
        border-radius: 12px;
        font-size: 0.8rem;
        font-weight: bold;
    }
    .badge-critical {
        background-color: #a855f7;
        color: white;
        padding: 3px 8px;
        border-radius: 12px;
        font-size: 0.8rem;
        font-weight: bold;
    }
    .itinerary-box {
        background: #1e293b;
        border-radius: 12px;
        padding: 20px;
        border: 1px solid rgba(255, 255, 255, 0.1);
    }
</style>
""", unsafe_allow_html=True)

st.title("🚀 ReRouteAI — Dynamic Travel Replanning Platform")
st.caption("Member 1 (AI Agent) + Member 2 (APIs & Events) + Member 3 (Frontend & SQLite)")

# Sidebar: Quick Load Demo Scenario
st.sidebar.header("🎯 Demo Quick-Presets")
if st.sidebar.button("Load TRIP001 Benchmark (Bengaluru → Goa)", use_container_width=True):
    st.session_state["trip_id"] = "TRIP001"
    st.session_state["source"] = "Bengaluru"
    st.session_state["destination"] = "Goa"
    st.session_state["travel_mode"] = "train"
    st.session_state["departure_time"] = "2026-09-20T08:00:00"
    st.session_state["budget"] = 15000.0
    st.session_state["preferences"] = "fastest route"
    st.sidebar.success("Loaded TRIP001 parameters!")

# Main Tabs
tab_trip, tab_disruption, tab_replan = st.tabs(["📝 1. Trip Setup", "⚠️ 2. Live Disruption Monitor", "🤖 3. AI Rerouting & Itinerary"])

# --- TAB 1: TRIP SETUP ---
with tab_trip:
    st.subheader("Step 1: Input & Register Trip Details")

    col1, col2 = st.columns(2)
    with col1:
        trip_id = st.text_input("Trip ID", value=st.session_state.get("trip_id", "TRIP001"))
        source = st.text_input("Origin Source", value=st.session_state.get("source", "Bengaluru"))
        destination = st.text_input("Destination City", value=st.session_state.get("destination", "Goa"))
        travel_mode = st.selectbox("Travel Mode", ["train", "bus", "flight"], index=["train", "bus", "flight"].index(st.session_state.get("travel_mode", "train")))

    with col2:
        departure_time = st.text_input("Departure Time (ISO)", value=st.session_state.get("departure_time", "2026-09-20T08:00:00"))
        budget = st.number_input("Trip Budget (₹ INR)", min_value=0.0, value=float(st.session_state.get("budget", 15000.0)), step=500.0)
        preferences = st.text_input("Travel Preferences", value=st.session_state.get("preferences", "fastest route"))

    if st.button("💾 Save & Register Trip", type="primary", use_container_width=True):
        if not trip_id or not source or not destination:
            st.error("Trip ID, Source, and Destination are required!")
        else:
            trip_data = {
                "trip_id": trip_id,
                "source": source,
                "destination": destination,
                "travel_mode": travel_mode,
                "departure_time": departure_time,
                "budget": budget,
                "preferences": preferences,
                "bookings": []
            }
            try:
                # Save to SQLite DB
                saved = save_trip(trip_data)
                st.session_state["active_trip_id"] = trip_id
                st.success(f"✅ Trip '{trip_id}' saved successfully in SQLite database!")
                st.json(saved)
            except Exception as e:
                st.error(f"Error saving trip: {e}")

# --- TAB 2: DISRUPTION MONITOR ---
with tab_disruption:
    active_trip_id = st.text_input("Active Trip ID to Monitor", value=st.session_state.get("active_trip_id", "TRIP001"))
    
    st.markdown("---")
    st.subheader("Simulate & Detect Travel Disruptions (Member 2 Service)")
    
    col_d1, col_d2, col_d3 = st.columns(3)
    with col_d1:
        d_type = st.selectbox("Disruption Type", ["delay", "weather_alert", "traffic_disruption", "cancellation"])
    with col_d2:
        d_delay = st.number_input("Delay Duration (Minutes)", min_value=0, value=120 if d_type == "delay" else 0)
    with col_d3:
        d_weather = st.selectbox("Weather Condition", ["none", "heavy_rain", "thunderstorm", "storm", "clear", "cloudy"])
        if d_weather == "none":
            d_weather = None

    if st.button("⚡ Trigger Simulated Disruption", use_container_width=True):
        # Fetch trip from DB
        trip = get_trip(active_trip_id)
        if not trip:
            st.error(f"Trip '{active_trip_id}' not found in SQLite DB. Please create it in Tab 1 first.")
        else:
            sim_payload = {
                "trip_id": active_trip_id,
                "source": trip["source"],
                "destination": trip["destination"],
                "travel_mode": trip["travel_mode"],
                "departure_time": trip["departure_time"],
                "budget": trip["budget"],
                "preferences": trip["preferences"],
                "disruption_type": d_type,
                "delay_minutes": d_delay,
                "weather_condition": d_weather
            }

            # Call Member 2 API if available or use local simulation logic
            try:
                r = httpx.post(f"{EVENTS_API_BASE}/simulate-disruption", json=sim_payload, timeout=5.0)
                if r.status_code == 200:
                    res = r.json()
                    st.success("✅ Disruption recorded via Member 2 API!")
                    # Sync to SQLite DB as well
                    if "event" in res:
                        save_disruption(res["event"])
                else:
                    st.warning(f"Member 2 API returned status {r.status_code}. Using local SQLite disruption logger.")
                    _create_local_disruption(sim_payload)
            except Exception:
                _create_local_disruption(sim_payload)

    st.markdown("### 📋 Active Recorded Disruptions for " + active_trip_id)
    
    # Retrieve disruptions from Member 2 API or SQLite DB
    events = []
    try:
        r_events = httpx.get(f"{EVENTS_API_BASE}/events/{active_trip_id}", timeout=3.0)
        if r_events.status_code == 200:
            events = r_events.json()
    except Exception:
        pass

    if not events:
        events = get_disruptions_for_trip(active_trip_id)

    if not events:
        st.info("No active disruption events recorded yet for this trip.")
    else:
        st.write(f"Total Active Events: **{len(events)}**")
        for idx, ev in enumerate(events, 1):
            sev = ev.get("severity", "medium").lower()
            card_class = f"disruption-card-{sev}" if sev in ["high", "medium", "critical"] else "disruption-card-medium"
            badge_class = f"badge-{sev}" if sev in ["high", "medium", "critical"] else "badge-medium"
            
            st.markdown(f"""
            <div class="{card_class}">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                    <h4 style="margin: 0; color: #f8fafc;">⚠️ Event #{idx}: {ev.get('event_type', '').upper()}</h4>
                    <span class="{badge_class}">{sev.upper()} SEVERITY</span>
                </div>
                <p style="margin: 8px 0 0 0; color: #cbd5e1;">{ev.get('description', '')}</p>
                <small style="color: #94a3b8;">Delay: {ev.get('delay_minutes', 0)} mins | Weather: {ev.get('weather_condition') or 'N/A'} | ID: {ev.get('event_id')}</small>
            </div>
            """, unsafe_allow_html=True)


def _create_local_disruption(payload):
    """Helper fallback to create disruption in SQLite DB directly if Member 2 API server is unreachable."""
    import uuid
    from datetime import datetime
    
    d_type = payload["disruption_type"]
    delay = payload.get("delay_minutes", 0)
    weather = payload.get("weather_condition")
    
    if d_type == "cancellation":
        sev = "critical"
        desc = f"{payload['travel_mode'].title()} service cancelled."
    elif weather in ["heavy_rain", "thunderstorm", "storm"] or delay >= 120:
        sev = "high"
        desc = f"Heavy rainfall/delay ({delay} mins) affecting {payload['travel_mode']} route."
    else:
        sev = "medium"
        desc = f"Traffic congestion/minor delay ({delay} mins)."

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
    st.success(f"Saved disruption event {disruption_obj['event_id']} locally to SQLite.")

# --- TAB 3: AI REROUTING & RESULTS ---
with tab_replan:
    st.subheader("Step 3: Trigger Member 1 AI Replanning & Review Updated Itinerary")

    replan_trip_id = st.text_input("Trip ID to Replan", value=st.session_state.get("active_trip_id", "TRIP001"), key="replan_id")

    if st.button("🤖 Replan Trip (Dispatch Events to AI Agent)", type="primary", use_container_width=True):
        with st.spinner("Collecting disruption events and invoking AI Agent..."):
            ai_result = None

            # 1. Try calling Member 2 Dispatch API
            try:
                r_dispatch = httpx.post(f"{EVENTS_API_BASE}/events/{replan_trip_id}/dispatch", timeout=5.0)
                if r_dispatch.status_code == 200:
                    dispatch_res = r_dispatch.json()
                    if "ai_status" in dispatch_res and dispatch_res["ai_status"].get("status") == "sent_to_ai":
                        ai_result = dispatch_res["ai_status"].get("ai_response")
            except Exception:
                pass

            # 2. If dispatch API didn't return full AI response directly, invoke AI Agent URL directly
            if not ai_result:
                trip = get_trip(replan_trip_id)
                disruptions = get_disruptions_for_trip(replan_trip_id)

                if not trip:
                    st.error(f"Trip '{replan_trip_id}' not found.")
                elif not disruptions:
                    st.warning(f"No disruption events recorded for trip '{replan_trip_id}'. Please simulate events in Tab 2 first.")
                else:
                    agent_payload = {
                        "trip": {
                            "trip_id": trip["trip_id"],
                            "source": trip["source"],
                            "destination": trip["destination"],
                            "travel_mode": trip["travel_mode"],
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
                        else:
                            st.error(f"AI Agent responded with HTTP {r_agent.status_code}")
                    except Exception as exc:
                        st.warning(f"Could not connect to AI Agent service at {AI_AGENT_BASE}. Using local AI Agent logic.")
                        # Fallback call local agent code directly
                        from agent.disruption_analyzer import analyze_disruptions
                        from agent.models import ReplanPayload, DisruptionItemPayload, TripPayload
                        from agent.itinerary_generator import generate_original_itinerary
                        from agent.llm_client import call_llm_replanner
                        from agent.validator import validate_replanned_itinerary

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

            if ai_result:
                st.session_state["latest_ai_result"] = ai_result
                st.success("🎉 Trip Replanning Completed Successfully!")

    # Display Latest AI Results
    if "latest_ai_result" in st.session_state:
        res = st.session_state["latest_ai_result"]

        st.markdown("### 🔍 Disruption Analysis Summary")
        an = res.get("analysis", {})
        col_a1, col_a2, col_a3, col_a4 = st.columns(4)
        col_a1.metric("Requires Replanning", "YES" if an.get("requires_replanning") else "NO")
        col_a2.metric("Events Analyzed", an.get("disruption_count", 0))
        col_a3.metric("Highest Severity", str(an.get("highest_severity", "")).upper())
        col_a4.metric("Disruption Types", ", ".join(an.get("disruptions", [])))

        st.info(f"**AI Impact Verdict:** {an.get('summary', '')}")

        st.markdown("---")
        st.markdown("### 🔄 Original vs. AI-Rerouted Itinerary")

        col_orig, col_new = st.columns(2)

        orig = res.get("original_itinerary", {})
        upd = res.get("updated_itinerary", {})

        with col_orig:
            st.markdown("#### ❌ ORIGINAL ITINERARY")
            st.write(f"**Transport Mode:** {orig.get('transport_mode', '').upper()}")
            st.write(f"**Route:** {orig.get('source')} ➔ {orig.get('destination')}")
            st.write(f"**Departure:** {orig.get('departure_time')}")
            st.write(f"**Est. Duration:** {orig.get('estimated_duration_minutes')} mins")
            st.write(f"**Total Cost:** ₹{orig.get('total_cost', 0):,.2f}")

        with col_new:
            st.markdown("#### ✅ AI-REROUTED ITINERARY")
            st.write(f"**Transport Mode:** {upd.get('transport_mode', '').upper()}")
            st.write(f"**Route:** {upd.get('source')} ➔ {upd.get('destination')}")
            st.write(f"**New Departure:** {upd.get('departure_time')}")
            st.write(f"**Est. Duration:** {upd.get('estimated_duration_minutes')} mins")
            st.write(f"**Total Cost:** ₹{upd.get('total_cost', 0):,.2f}")

        st.markdown("#### 💡 AI Reasoning / Explanation")
        st.success(upd.get("reason", "Replanning was completed based on multi-disruption analysis."))

        st.markdown("#### 🛡️ Itinerary Constraint Validation Breakdown")
        val = res.get("validation", {})
        col_v1, col_v2, col_v3, col_v4 = st.columns(4)
        col_v1.write(f"**Budget Check:** {'✅ Passed' if val.get('budget_check') else '❌ Failed'}")
        col_v2.write(f"**Time Check:** {'✅ Passed' if val.get('time_check') else '❌ Failed'}")
        col_v3.write(f"**Booking Check:** {'✅ Passed' if val.get('booking_check') else '❌ Failed'}")
        col_v4.write(f"**Preference Check:** {'✅ Passed' if val.get('preference_check') else '❌ Failed'}")

        if val.get("issues"):
            st.warning("Validation Issues: " + ", ".join(val.get("issues")))

        with st.expander("📄 View Full JSON Response"):
            st.json(res)
