import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from fastapi.testclient import TestClient
from main import app
from services.event_service import clear_events


class TestEventsAPI(unittest.TestCase):

    def setUp(self):
        clear_events()
        self.client = TestClient(app)

    # 1. Health check
    def test_health_check(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["service"], "ReRouteAI APIs and Events")

    # 2. Weather
    def test_weather_endpoint(self):
        response = self.client.get("/weather/Goa")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["location"], "Goa")
        self.assertIn("condition", data)
        self.assertIn("temperature", data)
        self.assertIn("alert", data)

    # 3. Route
    def test_route_endpoint(self):
        response = self.client.get("/route?source=Bengaluru&destination=Goa")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["source"], "Bengaluru")
        self.assertEqual(data["destination"], "Goa")
        self.assertEqual(data["estimated_distance_km"], 560)
        self.assertEqual(data["traffic_level"], "medium")

    # 4. Monitor trip
    def test_monitor_trip(self):
        payload = {
            "trip_id": "TRIP001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "train",
            "departure_time": "2026-09-20T08:00:00",
            "budget": 15000,
            "preferences": "fastest route"
        }
        response = self.client.post("/monitor-trip", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["trip_id"], "TRIP001")
        self.assertIn("weather", data)
        self.assertIn("route", data)
        self.assertIn("disruption_detected", data)

    # 5. Train delay
    def test_train_delay(self):
        payload = {
            "trip_id": "TRIP001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "train",
            "disruption_type": "delay",
            "delay_minutes": 120
        }
        response = self.client.post("/simulate-disruption", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["event"]["event_type"], "delay")
        self.assertEqual(data["event"]["travel_mode"], "train")
        self.assertEqual(data["event"]["delay_minutes"], 120)
        self.assertEqual(data["event"]["severity"], "high")
        self.assertTrue(data["event"]["event_id"].startswith("EVT-"))

    # 6. Bus delay
    def test_bus_delay(self):
        payload = {
            "trip_id": "TRIP002",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "bus",
            "disruption_type": "delay",
            "delay_minutes": 45
        }
        response = self.client.post("/simulate-disruption", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["event"]["event_type"], "delay")
        self.assertEqual(data["event"]["travel_mode"], "bus")
        self.assertEqual(data["event"]["delay_minutes"], 45)
        self.assertEqual(data["event"]["severity"], "medium")

    # 7. Flight delay
    def test_flight_delay(self):
        payload = {
            "trip_id": "TRIP003",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "flight",
            "disruption_type": "delay",
            "delay_minutes": 150
        }
        response = self.client.post("/simulate-disruption", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["event"]["event_type"], "delay")
        self.assertEqual(data["event"]["travel_mode"], "flight")
        self.assertEqual(data["event"]["delay_minutes"], 150)
        self.assertEqual(data["event"]["severity"], "high")

    # 8. Train cancellation
    def test_train_cancellation(self):
        payload = {
            "trip_id": "TRIP001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "train",
            "disruption_type": "cancellation"
        }
        response = self.client.post("/simulate-disruption", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["event"]["event_type"], "cancellation")
        self.assertEqual(data["event"]["travel_mode"], "train")
        self.assertEqual(data["event"]["severity"], "critical")

    # 9. Bus cancellation
    def test_bus_cancellation(self):
        payload = {
            "trip_id": "TRIP002",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "bus",
            "disruption_type": "cancellation"
        }
        response = self.client.post("/simulate-disruption", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["event"]["event_type"], "cancellation")
        self.assertEqual(data["event"]["travel_mode"], "bus")
        self.assertEqual(data["event"]["severity"], "critical")

    # 10. Flight cancellation
    def test_flight_cancellation(self):
        payload = {
            "trip_id": "TRIP003",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "flight",
            "disruption_type": "cancellation"
        }
        response = self.client.post("/simulate-disruption", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["event"]["event_type"], "cancellation")
        self.assertEqual(data["event"]["travel_mode"], "flight")
        self.assertEqual(data["event"]["severity"], "critical")

    # 11. Heavy rain
    def test_heavy_rain(self):
        payload = {
            "trip_id": "TRIP001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "train",
            "disruption_type": "weather_alert",
            "weather_condition": "heavy_rain"
        }
        response = self.client.post("/simulate-disruption", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["event"]["event_type"], "weather_alert")
        self.assertEqual(data["event"]["weather_condition"], "heavy_rain")
        self.assertEqual(data["event"]["severity"], "high")

    # 12. Heavy traffic
    def test_heavy_traffic(self):
        payload = {
            "trip_id": "TRIP001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "bus",
            "disruption_type": "traffic_disruption"
        }
        response = self.client.post("/simulate-disruption", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["event"]["event_type"], "traffic_disruption")
        self.assertEqual(data["event"]["severity"], "medium")

    # 13. Multiple disruptions for one trip
    def test_multiple_disruptions_for_one_trip(self):
        self.client.post("/simulate-disruption", json={
            "trip_id": "TRIP001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "train",
            "disruption_type": "delay",
            "delay_minutes": 120
        })
        self.client.post("/simulate-disruption", json={
            "trip_id": "TRIP001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "train",
            "disruption_type": "weather_alert",
            "weather_condition": "heavy_rain"
        })
        self.client.post("/simulate-disruption", json={
            "trip_id": "TRIP001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "train",
            "disruption_type": "traffic_disruption"
        })

        response = self.client.get("/events/TRIP001")
        self.assertEqual(response.status_code, 200)
        events = response.json()
        self.assertEqual(len(events), 3)
        event_types = [e["event_type"] for e in events]
        self.assertIn("delay", event_types)
        self.assertIn("weather_alert", event_types)
        self.assertIn("traffic_disruption", event_types)

    # 14. Negative delay rejection
    def test_negative_delay_rejection(self):
        payload = {
            "trip_id": "TRIP001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "train",
            "disruption_type": "delay",
            "delay_minutes": -30
        }
        response = self.client.post("/simulate-disruption", json=payload)
        self.assertEqual(response.status_code, 422)

    # 15. Invalid travel mode rejection
    def test_invalid_travel_mode_rejection(self):
        payload = {
            "trip_id": "TRIP001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "spaceship",
            "disruption_type": "delay"
        }
        response = self.client.post("/simulate-disruption", json=payload)
        self.assertEqual(response.status_code, 422)

    # 16. Invalid disruption type rejection
    def test_invalid_disruption_type_rejection(self):
        payload = {
            "trip_id": "TRIP001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "train",
            "disruption_type": "meteor_strike"
        }
        response = self.client.post("/simulate-disruption", json=payload)
        self.assertEqual(response.status_code, 422)

    # 17. Multiple-event AI dispatch
    def test_multiple_event_ai_dispatch(self):
        self.client.post("/simulate-disruption", json={
            "trip_id": "TRIP001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "train",
            "disruption_type": "delay",
            "delay_minutes": 120
        })
        self.client.post("/simulate-disruption", json={
            "trip_id": "TRIP001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "train",
            "disruption_type": "weather_alert",
            "weather_condition": "heavy_rain"
        })

        response = self.client.post("/events/TRIP001/dispatch")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["trip_id"], "TRIP001")
        self.assertEqual(data["event_count"], 2)
        self.assertEqual(len(data["disruptions"]), 2)
        self.assertIn("ai_status", data)

    # 18. AI Agent unavailable fallback
    def test_ai_agent_unavailable_fallback(self):
        old_url = os.environ.pop("AI_AGENT_URL", None)
        try:
            self.client.post("/simulate-disruption", json={
                "trip_id": "TRIP001",
                "source": "Bengaluru",
                "destination": "Goa",
                "travel_mode": "train",
                "disruption_type": "delay",
                "delay_minutes": 120
            })

            response = self.client.post("/events/TRIP001/dispatch")
            self.assertEqual(response.status_code, 200)
            data = response.json()
            ai_status = data["ai_status"]
            self.assertEqual(ai_status["status"], "event_ready_for_ai")
            self.assertEqual(ai_status["mode"], "simulated")
            self.assertIn("combined_payload", ai_status)

            response_404 = self.client.post("/events/NONEXISTENT_TRIP/dispatch")
            self.assertEqual(response_404.status_code, 404)
        finally:
            if old_url is not None:
                os.environ["AI_AGENT_URL"] = old_url

    # 19. Verify all 7 trip fields preserved in contract_payload and combined_payload for TRIP003
    def test_trip003_all_fields_preserved(self):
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
        r_sim = self.client.post("/simulate-disruption", json=payload)
        self.assertEqual(r_sim.status_code, 200)
        sim_data = r_sim.json()
        contract_trip = sim_data["ai_status"]["contract_payload"]["trip"]

        self.assertEqual(contract_trip["trip_id"], "TRIP003")
        self.assertEqual(contract_trip["source"], "Chennai")
        self.assertEqual(contract_trip["destination"], "Hyderabad")
        self.assertEqual(contract_trip["travel_mode"], "flight")
        self.assertEqual(contract_trip["departure_time"], "2026-09-22T14:30:00")
        self.assertEqual(contract_trip["budget"], 25000)
        self.assertEqual(contract_trip["preferences"], "comfortable travel")

        r_disp = self.client.post("/events/TRIP003/dispatch")
        self.assertEqual(r_disp.status_code, 200)
        disp_data = r_disp.json()
        combined_trip = disp_data["ai_status"]["combined_payload"]["trip"]

        self.assertEqual(combined_trip["trip_id"], "TRIP003")
        self.assertEqual(combined_trip["source"], "Chennai")
        self.assertEqual(combined_trip["destination"], "Hyderabad")
        self.assertEqual(combined_trip["travel_mode"], "flight")
        self.assertEqual(combined_trip["departure_time"], "2026-09-22T14:30:00")
        self.assertEqual(combined_trip["budget"], 25000)
        self.assertEqual(combined_trip["preferences"], "comfortable travel")


if __name__ == "__main__":
    unittest.main(verbosity=2)

