import os
import sys
import time
import threading
from datetime import datetime
from fastapi.testclient import TestClient
import uvicorn

# Ensure root directory modules are importable
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from events_api.main import app as events_app
from events_api.services.event_service import clear_events
from agent.main import app as agent_app
from database.sqlite_db import (
    init_db,
    save_trip,
    get_trip,
    get_disruptions_for_trip,
    get_latest_itinerary
)

# Set AI_AGENT_URL env var to point to live AI Agent port 8001
os.environ["AI_AGENT_URL"] = "http://127.0.0.1:8001/agent/replan"


def start_ai_agent_server():
    """Starts Member 1 AI Agent FastAPI server on port 8001 in a daemon thread."""
    try:
        uvicorn.run(agent_app, host="127.0.0.1", port=8001, log_level="warning")
    except Exception as e:
        print(f"[WARN] AI Agent server error: {e}")


def run_e2e_demo():
    print("=" * 70)
    print("ReRouteAI - REAL DISPATCH END-TO-END INTEGRATION TEST")
    print("=" * 70)

    # 1. Reset state
    clear_events()
    
    # Start AI Agent server on port 8001 if not already running
    print("\n[STEP 0] Launching Member 1 AI Agent server on http://127.0.0.1:8001...")
    agent_thread = threading.Thread(target=start_ai_agent_server, daemon=True)
    agent_thread.start()
    time.sleep(1.5)  # Wait for server to bind to socket

    events_client = TestClient(events_app)

    # -------------------------------------------------------------
    # 1. CREATE TRIP001 IN SQLITE DATABASE
    # -------------------------------------------------------------
    print("\n[STEP 1] Registering trip TRIP001 (Bengaluru -> Goa, Train, INR 15,000)...")
    trip_data = {
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "departure_time": "2026-09-20T08:00:00",
        "budget": 15000.0,
        "preferences": "fastest route",
        "bookings": [{"booking_id": "B001", "name": "Goa Beach Resort", "confirmed": True}]
    }

    saved_trip = save_trip(trip_data)
    assert saved_trip["trip_id"] == "TRIP001"
    assert saved_trip["source"] == "Bengaluru"
    assert saved_trip["destination"] == "Goa"
    assert saved_trip["budget"] == 15000.0
    print("[OK] Step 1 Passed: TRIP001 registered in SQLite database.")

    # -------------------------------------------------------------
    # 2. CREATE 3 DISRUPTIONS VIA POST /simulate-disruption
    # -------------------------------------------------------------
    print("\n[STEP 2] Simulating 3 disruptions via Member 2 API POST /simulate-disruption...")

    # Disruption 1: 120-minute Train Delay
    r1 = events_client.post("/simulate-disruption", json={
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "departure_time": "2026-09-20T08:00:00",
        "budget": 15000.0,
        "preferences": "fastest route",
        "disruption_type": "delay",
        "delay_minutes": 120
    })
    assert r1.status_code == 200, f"Disruption 1 failed: {r1.text}"
    print("  Disruption 1 created: 120-minute delay")

    # Disruption 2: Heavy Rain
    r2 = events_client.post("/simulate-disruption", json={
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "departure_time": "2026-09-20T08:00:00",
        "budget": 15000.0,
        "preferences": "fastest route",
        "disruption_type": "weather_alert",
        "weather_condition": "heavy_rain"
    })
    assert r2.status_code == 200, f"Disruption 2 failed: {r2.text}"
    print("  Disruption 2 created: Heavy rain alert")

    # Disruption 3: Heavy Traffic
    r3 = events_client.post("/simulate-disruption", json={
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "departure_time": "2026-09-20T08:00:00",
        "budget": 15000.0,
        "preferences": "fastest route",
        "disruption_type": "traffic_disruption"
    })
    assert r3.status_code == 200, f"Disruption 3 failed: {r3.text}"
    print("  Disruption 3 created: Heavy traffic disruption")

    print("[OK] Step 2 Passed: 3 disruptions successfully triggered via Member 2 API.")

    # -------------------------------------------------------------
    # 3. VERIFY GET /events/TRIP001 RETURNS ALL 3 EVENTS
    # -------------------------------------------------------------
    print("\n[STEP 3] Verifying GET /events/TRIP001 returns all 3 recorded disruption events...")
    r_get = events_client.get("/events/TRIP001")
    assert r_get.status_code == 200, f"GET /events/TRIP001 failed: {r_get.text}"
    events_list = r_get.json()
    assert len(events_list) == 3, f"Expected 3 events, got {len(events_list)}"
    
    event_types = [e["event_type"] for e in events_list]
    assert "delay" in event_types
    assert "weather_alert" in event_types
    assert "traffic_disruption" in event_types
    print(f"[OK] Step 3 Passed: GET /events/TRIP001 returned 3 events: {', '.join(event_types)}.")

    # -------------------------------------------------------------
    # 4. CALL ACTUAL MEMBER 2 DISPATCH ENDPOINT
    # -------------------------------------------------------------
    print("\n[STEP 4] Calling actual Member 2 dispatch endpoint: POST /events/TRIP001/dispatch...")
    r_dispatch = events_client.post("/events/TRIP001/dispatch")
    assert r_dispatch.status_code == 200, f"Dispatch failed: {r_dispatch.text}"
    dispatch_res = r_dispatch.json()

    assert dispatch_res["success"] is True
    assert dispatch_res["trip_id"] == "TRIP001"
    assert dispatch_res["event_count"] == 3
    print("[OK] Step 4 Passed: POST /events/TRIP001/dispatch returned success=True.")

    # -------------------------------------------------------------
    # 5. VERIFY DISPATCH COMBINED PAYLOAD & HTTP TRANSMISSION TO MEMBER 1
    # -------------------------------------------------------------
    print("\n[STEP 5] Verifying combined payload was sent to Member 1 AI Agent at POST /agent/replan...")
    ai_status = dispatch_res.get("ai_status", {})
    assert ai_status.get("status") == "sent_to_ai", f"Expected 'sent_to_ai', got {ai_status}"
    assert ai_status.get("mode") == "live", f"Expected 'live', got {ai_status}"
    print("[OK] Step 5 Passed: Member 2 successfully transmitted combined payload to Member 1 AI Agent.")

    # -------------------------------------------------------------
    # 6. VERIFY AI AGENT RESPONSE CONTAINS ALL REQUIRED FIELDS
    # -------------------------------------------------------------
    print("\n[STEP 6] Verifying AI Agent response fields (analysis, original_itinerary, updated_itinerary, validation)...")
    ai_response = ai_status.get("ai_response")
    assert ai_response is not None, "Missing ai_response in dispatch result!"
    assert ai_response["status"] == "success"
    assert ai_response["trip_id"] == "TRIP001"

    # Verify Analysis
    analysis = ai_response.get("analysis", {})
    assert "requires_replanning" in analysis
    assert "disruption_count" in analysis
    assert "highest_severity" in analysis
    assert "disruptions" in analysis
    assert analysis["requires_replanning"] is True
    assert analysis["disruption_count"] == 3
    assert analysis["highest_severity"] == "high"
    print(f"  Analysis: count={analysis['disruption_count']}, highest_severity={analysis['highest_severity']}, requires_replanning={analysis['requires_replanning']}")

    # Verify Original Itinerary
    original = ai_response.get("original_itinerary", {})
    assert "transport_mode" in original
    assert "source" in original
    assert "destination" in original
    assert original["transport_mode"] == "train"
    assert original["source"] == "Bengaluru"
    assert original["destination"] == "Goa"
    print(f"  Original Itinerary: {original['source']} -> {original['destination']} via {original['transport_mode'].upper()}")

    # Verify Updated Itinerary
    updated = ai_response.get("updated_itinerary", {})
    assert "transport_mode" in updated
    assert "reason" in updated
    assert "total_cost" in updated
    assert "estimated_duration_minutes" in updated
    assert updated["total_cost"] <= 15000.0, f"Total cost {updated['total_cost']} exceeded budget 15000"
    print(f"  Updated Itinerary: mode={updated['transport_mode'].upper()}, cost=INR {updated['total_cost']}, reason='{updated['reason']}'")

    # Verify Validation
    validation = ai_response.get("validation", {})
    assert "valid" in validation
    assert "budget_check" in validation
    assert "time_check" in validation
    assert "booking_check" in validation
    assert "preference_check" in validation
    assert validation["valid"] is True
    assert validation["budget_check"] is True
    print(f"  Validation: valid={validation['valid']}, budget_check={validation['budget_check']}, booking_check={validation['booking_check']}")

    print("[OK] Step 6 Passed: AI Agent response contains valid analysis, itineraries, and validation breakdown.")

    # -------------------------------------------------------------
    # 7. VERIFY SQLITE DATABASE PERSISTENCE
    # -------------------------------------------------------------
    print("\n[STEP 7] Verifying updated itinerary was automatically saved in SQLite database...")
    saved_itin = get_latest_itinerary("TRIP001", "updated")
    assert saved_itin is not None, "Updated itinerary was not saved in SQLite!"
    assert saved_itin["trip_id"] == "TRIP001"
    assert saved_itin["transport_mode"] == updated["transport_mode"]
    assert saved_itin["cost"] == float(updated["total_cost"])
    print(f"[OK] Step 7 Passed: Updated itinerary verified in SQLite DB (transport_mode={saved_itin['transport_mode']}, cost=INR {saved_itin['cost']}).")

    print("\n" + "=" * 70)
    print("REAL DISPATCH END-TO-END INTEGRATION TEST PASSED 100%!")
    print("=" * 70)


if __name__ == "__main__":
    run_e2e_demo()
