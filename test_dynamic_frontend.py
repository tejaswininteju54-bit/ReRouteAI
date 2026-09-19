import sys
import os

# Dynamically locate ReRouteAI project root directory
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Ensure stdout supports UTF-8 on Windows terminal
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from app import (
    generate_simulated_alternatives,
    generate_simulated_weather,
    get_unique_disruptions,
    recalculate_itinerary_with_activities,
    ALLOWED_TRAVEL_MODES
)

def run_dynamic_frontend_tests():
    print("==================================================")
    print("  ReRouteAI FULLY DYNAMIC FRONTEND INTEGRATION TEST")
    print("==================================================")

    all_passed = True

    # -------------------------------------------------------------
    # TEST 1: Delhi -> Mumbai Example with 120m Delay & Activities
    # -------------------------------------------------------------
    print("\n--------------------------------------------------")
    print("TEST 1: Delhi ➔ Mumbai (Prompt Example Test Case)")
    print("--------------------------------------------------")
    trip1 = {
        "trip_id": "TRIP_DEL_MUM",
        "source": "Delhi",
        "destination": "Mumbai",
        "travel_mode": "train",
        "departure_time": "2026-10-01T09:00:00",
        "budget": 15000.0,
        "preferences": "Fastest route",
        "activities": [
            {"time": "13:00", "name": "Lunch", "booking": True},
            {"time": "14:00", "name": "Mall", "booking": False},
            {"time": "14:30", "name": "Park", "booking": False}
        ]
    }
    disruptions1 = [
        {
            "event_id": "EVT-DEL-1",
            "event_type": "delay",
            "severity": "high",
            "description": "120-minute train delay reported on Delhi-Mumbai corridor",
            "delay_minutes": 120
        },
        {
            "event_id": "EVT-DEL-2",
            "event_type": "weather_alert",
            "weather_condition": "heavy_rain",
            "description": "Heavy rain alert"
        }
    ]

    recalc1 = recalculate_itinerary_with_activities(trip1, disruptions1)
    print(f"Trip: {recalc1['source']} ➔ {recalc1['destination']} ({recalc1['travel_mode']})")
    print(f"Original Departure: {recalc1['original_departure']} | Disruption Delay: {recalc1['total_delay_minutes']} mins")
    print(f"Updated Departure: {recalc1['updated_departure']} | Updated Arrival: {recalc1['updated_arrival']}")

    # Assert valid travel_mode for AI Agent payload
    if recalc1["travel_mode"].lower() not in ALLOWED_TRAVEL_MODES:
        print(f"❌ Test 1 Failed: Invalid travel mode '{recalc1['travel_mode']}' for AI Agent payload!")
        all_passed = False

    # Assert source/destination
    if recalc1["source"] != "Delhi" or recalc1["destination"] != "Mumbai":
        print("❌ Test 1 Failed: Source/Destination mismatch!")
        all_passed = False

    # Verify original activities
    print("Original Planned Activities:")
    for o_act in recalc1["original_activities"]:
        print(f"  • {o_act['time']} — {o_act['name']}")

    # Verify updated activities shifted intelligently by +120m
    print("Rescheduled Activities (+120 min delay shift):")
    expected_shifts1 = {"Lunch": "3:00 PM", "Mall": "4:00 PM", "Park": "4:30 PM"}
    for u_act in recalc1["updated_activities"]:
        print(f"  • {u_act['time']} — {u_act['name']} ({u_act['status']})")
        exp_t = expected_shifts1.get(u_act["name"].split(" (")[0])
        if exp_t and u_act["time"] != exp_t:
            print(f"❌ Activity {u_act['name']} shifted to {u_act['time']}, expected {exp_t}")
            all_passed = False

    # Assert no invented activities or hardcoded Bengaluru/Goa text
    activity_names1 = [a["name"].split(" (")[0] for a in recalc1["updated_activities"]]
    if any(n not in ["Lunch", "Mall", "Park"] for n in activity_names1):
        print(f"❌ Test 1 Failed: Invented unauthorized activity! Got: {activity_names1}")
        all_passed = False

    # -------------------------------------------------------------
    # TEST 2: Kolkata -> Darjeeling with Bus Travel Mode
    # -------------------------------------------------------------
    print("\n--------------------------------------------------")
    print("TEST 2: Kolkata ➔ Darjeeling (Bus Travel Mode)")
    print("--------------------------------------------------")
    trip2 = {
        "trip_id": "TRIP_KOL_DAR",
        "source": "Kolkata",
        "destination": "Darjeeling",
        "travel_mode": "bus",
        "departure_time": "2026-11-05T07:00:00",
        "budget": 8000.0,
        "preferences": "Eco-friendly",
        "activities": [
            {"time": "12:30", "name": "Tea Garden Tour", "booking": True},
            {"time": "15:00", "name": "Toy Train Ride", "booking": True}
        ]
    }
    disruptions2 = [
        {
            "event_id": "EVT-KOL-1",
            "event_type": "delay",
            "severity": "medium",
            "description": "60-minute highway congestion delay",
            "delay_minutes": 60
        }
    ]

    recalc2 = recalculate_itinerary_with_activities(trip2, disruptions2)
    print(f"Trip: {recalc2['source']} ➔ {recalc2['destination']} ({recalc2['travel_mode']})")
    print(f"Original Departure: {recalc2['original_departure']} | Disruption Delay: {recalc2['total_delay_minutes']} mins")
    
    expected_shifts2 = {"Tea Garden Tour": "1:30 PM", "Toy Train Ride": "4:00 PM"}
    for u_act in recalc2["updated_activities"]:
        print(f"  • {u_act['time']} — {u_act['name']} ({u_act['status']})")
        exp_t = expected_shifts2.get(u_act["name"].split(" (")[0])
        if exp_t and u_act["time"] != exp_t:
            print(f"❌ Activity {u_act['name']} shifted to {u_act['time']}, expected {exp_t}")
            all_passed = False

    # -------------------------------------------------------------
    # TEST 3: Smart Alternatives & Weather API Verification
    # -------------------------------------------------------------
    print("\n--------------------------------------------------")
    print("TEST 3: Smart Alternatives & Weather Verification")
    print("--------------------------------------------------")
    weather = generate_simulated_weather("Darjeeling")
    print(f"Darjeeling Weather: {weather['condition']}, {weather['temperature']}, Rain Prob: {weather['rain_probability']}")

    alts = generate_simulated_alternatives("Kolkata", "Darjeeling", "bus", "2026-11-05", "07:00:00", 8000.0, "Eco-friendly")
    print(f"Kolkata ➔ Darjeeling Bus Alternatives ({len(alts)}):")
    for alt in alts:
        print(f"  • {alt['operator']} ({alt['number']}): {alt['departure']} ➔ {alt['arrival']} | ₹{alt['price']:,.2f} | {alt['seats_available']}")

    print("\n==================================================")
    if all_passed:
        print("✅ ALL FULLY DYNAMIC FRONTEND INTEGRATION TESTS PASSED SUCCESSFULLY!")
    else:
        print("❌ SOME TESTS FAILED. PLEASE REVIEW LOGS.")
    print("==================================================")

    return all_passed

if __name__ == "__main__":
    success = run_dynamic_frontend_tests()
    sys.exit(0 if success else 1)
