import os
import pytest
from fastapi.testclient import TestClient
from main import app
from services.event_service import clear_events

client = TestClient(app)


def setup_function():
    clear_events()


# 1. Health check
def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "ReRouteAI APIs and Events"


# 2. Weather
def test_weather_endpoint():
    response = client.get("/weather/Goa")
    assert response.status_code == 200
    data = response.json()
    assert data["location"] == "Goa"
    assert "condition" in data
    assert "temperature" in data
    assert "alert" in data


# 3. Route
def test_route_endpoint():
    response = client.get("/route?source=Bengaluru&destination=Goa")
    assert response.status_code == 200
    data = response.json()
    assert data["source"] == "Bengaluru"
    assert data["destination"] == "Goa"
    assert data["estimated_distance_km"] == 560
    assert data["traffic_level"] == "medium"


# 4. Monitor trip
def test_monitor_trip():
    payload = {
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "departure_time": "2026-09-20T08:00:00",
        "budget": 15000,
        "preferences": "fastest route"
    }
    response = client.post("/monitor-trip", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["trip_id"] == "TRIP001"
    assert "weather" in data
    assert "route" in data
    assert "disruption_detected" in data


# 5. Train delay
def test_train_delay():
    payload = {
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "disruption_type": "delay",
        "delay_minutes": 120
    }
    response = client.post("/simulate-disruption", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["event"]["event_type"] == "delay"
    assert data["event"]["travel_mode"] == "train"
    assert data["event"]["delay_minutes"] == 120
    assert data["event"]["severity"] == "high"
    assert data["event"]["event_id"].startswith("EVT-")


# 6. Bus delay
def test_bus_delay():
    payload = {
        "trip_id": "TRIP002",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "bus",
        "disruption_type": "delay",
        "delay_minutes": 45
    }
    response = client.post("/simulate-disruption", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["event"]["event_type"] == "delay"
    assert data["event"]["travel_mode"] == "bus"
    assert data["event"]["delay_minutes"] == 45
    assert data["event"]["severity"] == "medium"


# 7. Flight delay
def test_flight_delay():
    payload = {
        "trip_id": "TRIP003",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "flight",
        "disruption_type": "delay",
        "delay_minutes": 150
    }
    response = client.post("/simulate-disruption", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["event"]["event_type"] == "delay"
    assert data["event"]["travel_mode"] == "flight"
    assert data["event"]["delay_minutes"] == 150
    assert data["event"]["severity"] == "high"


# 8. Train cancellation
def test_train_cancellation():
    payload = {
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "disruption_type": "cancellation"
    }
    response = client.post("/simulate-disruption", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["event"]["event_type"] == "cancellation"
    assert data["event"]["travel_mode"] == "train"
    assert data["event"]["severity"] == "critical"


# 9. Bus cancellation
def test_bus_cancellation():
    payload = {
        "trip_id": "TRIP002",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "bus",
        "disruption_type": "cancellation"
    }
    response = client.post("/simulate-disruption", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["event"]["event_type"] == "cancellation"
    assert data["event"]["travel_mode"] == "bus"
    assert data["event"]["severity"] == "critical"


# 10. Flight cancellation
def test_flight_cancellation():
    payload = {
        "trip_id": "TRIP003",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "flight",
        "disruption_type": "cancellation"
    }
    response = client.post("/simulate-disruption", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["event"]["event_type"] == "cancellation"
    assert data["event"]["travel_mode"] == "flight"
    assert data["event"]["severity"] == "critical"


# 11. Heavy rain
def test_heavy_rain():
    payload = {
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "disruption_type": "weather_alert",
        "weather_condition": "heavy_rain"
    }
    response = client.post("/simulate-disruption", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["event"]["event_type"] == "weather_alert"
    assert data["event"]["weather_condition"] == "heavy_rain"
    assert data["event"]["severity"] == "high"


# 12. Heavy traffic
def test_heavy_traffic():
    payload = {
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "bus",
        "disruption_type": "traffic_disruption"
    }
    response = client.post("/simulate-disruption", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["event"]["event_type"] == "traffic_disruption"
    assert data["event"]["severity"] == "medium"


# 13. Multiple disruptions for one trip
def test_multiple_disruptions_for_one_trip():
    # 1. Train delay
    client.post("/simulate-disruption", json={
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "disruption_type": "delay",
        "delay_minutes": 120
    })
    # 2. Heavy rain
    client.post("/simulate-disruption", json={
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "disruption_type": "weather_alert",
        "weather_condition": "heavy_rain"
    })
    # 3. Heavy traffic
    client.post("/simulate-disruption", json={
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "disruption_type": "traffic_disruption"
    })

    # Retrieve events for TRIP001
    response = client.get("/events/TRIP001")
    assert response.status_code == 200
    events = response.json()
    assert len(events) == 3
    event_types = [e["event_type"] for e in events]
    assert "delay" in event_types
    assert "weather_alert" in event_types
    assert "traffic_disruption" in event_types


# 14. Negative delay rejection
def test_negative_delay_rejection():
    payload = {
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "disruption_type": "delay",
        "delay_minutes": -30
    }
    response = client.post("/simulate-disruption", json=payload)
    assert response.status_code == 422


# 15. Invalid travel mode rejection
def test_invalid_travel_mode_rejection():
    payload = {
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "spaceship",
        "disruption_type": "delay"
    }
    response = client.post("/simulate-disruption", json=payload)
    assert response.status_code == 422


# 16. Invalid disruption type rejection
def test_invalid_disruption_type_rejection():
    payload = {
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "disruption_type": "meteor_strike"
    }
    response = client.post("/simulate-disruption", json=payload)
    assert response.status_code == 422


# 17. Multiple-event AI dispatch
def test_multiple_event_ai_dispatch():
    # Simulate two events for TRIP001
    client.post("/simulate-disruption", json={
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "disruption_type": "delay",
        "delay_minutes": 120
    })
    client.post("/simulate-disruption", json={
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "disruption_type": "weather_alert",
        "weather_condition": "heavy_rain"
    })

    # Dispatch combined payload
    response = client.post("/events/TRIP001/dispatch")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["trip_id"] == "TRIP001"
    assert data["event_count"] == 2
    assert len(data["disruptions"]) == 2
    assert "ai_status" in data


# 18. AI Agent unavailable fallback
def test_ai_agent_unavailable_fallback(monkeypatch):
    # Ensure AI_AGENT_URL is unset to test fallback mode
    monkeypatch.delenv("AI_AGENT_URL", raising=False)

    # Simulate disruption
    client.post("/simulate-disruption", json={
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train",
        "disruption_type": "delay",
        "delay_minutes": 120
    })

    # Dispatch to AI
    response = client.post("/events/TRIP001/dispatch")
    assert response.status_code == 200
    data = response.json()
    ai_status = data["ai_status"]
    assert ai_status["status"] == "event_ready_for_ai"
    assert ai_status["mode"] == "simulated"
    assert "combined_payload" in ai_status
    assert ai_status["combined_payload"]["trip"]["trip_id"] == "TRIP001"

    # Test 404 for dispatching trip with no events
    response_404 = client.post("/events/NONEXISTENT_TRIP/dispatch")
    assert response_404.status_code == 404


# 19. Verify all 7 trip fields preserved in contract_payload and combined_payload for TRIP003
def test_trip003_all_fields_preserved():
    payload = {
        "trip_id": "TRIP003",
        "source": "Chennai",
        "destination": "Hyderabad",
        "travel_mode": "flight",
        "departure_time": "2026-09-22T14:30:00",
        "budget": 25000,
        "preferences": "comfortable travel",
        "disruption_type": "delay",
        "delay_minutes": 90
    }
    # Simulate disruption
    r_sim = client.post("/simulate-disruption", json=payload)
    assert r_sim.status_code == 200
    sim_data = r_sim.json()
    contract_trip = sim_data["ai_status"]["contract_payload"]["trip"]
    
    assert contract_trip["trip_id"] == "TRIP003"
    assert contract_trip["source"] == "Chennai"
    assert contract_trip["destination"] == "Hyderabad"
    assert contract_trip["travel_mode"] == "flight"
    assert contract_trip["departure_time"] == "2026-09-22T14:30:00"
    assert contract_trip["budget"] == 25000
    assert contract_trip["preferences"] == "comfortable travel"

    # Dispatch to AI
    r_disp = client.post("/events/TRIP003/dispatch")
    assert r_disp.status_code == 200
    disp_data = r_disp.json()
    combined_trip = disp_data["ai_status"]["combined_payload"]["trip"]

    assert combined_trip["trip_id"] == "TRIP003"
    assert combined_trip["source"] == "Chennai"
    assert combined_trip["destination"] == "Hyderabad"
    assert combined_trip["travel_mode"] == "flight"
    assert combined_trip["departure_time"] == "2026-09-22T14:30:00"
    assert combined_trip["budget"] == 25000
    assert combined_trip["preferences"] == "comfortable travel"


if __name__ == "__main__":
    pytest.main(["-v", __file__])

