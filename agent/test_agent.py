import os
import sys
import unittest
from fastapi.testclient import TestClient

# Ensure root directory and agent directory are in import path
sys.path.insert(0, os.path.abspath(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from agent.main import app
from agent.disruption_analyzer import analyze_disruptions, evaluate_single_disruption
from agent.models import DisruptionItemPayload, TripPayload
from agent.constraint_checker import check_constraints
from agent.validator import validate_replanned_itinerary
from agent.llm_client import call_llm_replanner

client = TestClient(app)


class TestMember1AIAgent(unittest.TestCase):

    def test_health_check(self):
        response = client.get("/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["role"], "Member 1 — AI Agent")

    def test_severity_evaluation_rules(self):
        # Cancellation -> critical
        canc = DisruptionItemPayload(event_type="cancellation", description="Train cancelled")
        self.assertEqual(evaluate_single_disruption(canc), "critical")

        # Heavy rain -> high
        rain = DisruptionItemPayload(event_type="weather_alert", weather_condition="heavy_rain", description="Heavy rainfall")
        self.assertEqual(evaluate_single_disruption(rain), "high")

        # Delay >= 120 -> high
        d120 = DisruptionItemPayload(event_type="delay", delay_minutes=120, description="Train delayed 120m")
        self.assertEqual(evaluate_single_disruption(d120), "high")

        # Delay 45m -> medium
        d45 = DisruptionItemPayload(event_type="delay", delay_minutes=45, description="Bus delayed 45m")
        self.assertEqual(evaluate_single_disruption(d45), "medium")

        # Traffic disruption -> medium
        traffic = DisruptionItemPayload(event_type="traffic_disruption", description="Traffic jam")
        self.assertEqual(evaluate_single_disruption(traffic), "medium")

    def test_multiple_disruption_analysis(self):
        d1 = DisruptionItemPayload(event_type="delay", delay_minutes=120, description="120 min delay")
        d2 = DisruptionItemPayload(event_type="weather_alert", weather_condition="heavy_rain", description="Heavy rain")
        d3 = DisruptionItemPayload(event_type="traffic_disruption", description="Heavy traffic")

        analysis = analyze_disruptions([d1, d2, d3])
        self.assertEqual(analysis.disruption_count, 3)
        self.assertTrue(analysis.requires_replanning)
        self.assertEqual(analysis.highest_severity, "high")
        self.assertIn("delay", analysis.disruptions)
        self.assertIn("weather_alert", analysis.disruptions)
        self.assertIn("traffic_disruption", analysis.disruptions)

    def test_valid_replan_endpoint(self):
        payload = {
            "trip": {
                "trip_id": "TRIP001",
                "source": "Bengaluru",
                "destination": "Goa",
                "travel_mode": "train",
                "departure_time": "2026-09-20T08:00:00",
                "budget": 15000,
                "preferences": "fastest route",
                "bookings": []
            },
            "disruptions": [
                {
                    "event_id": "EVT-001",
                    "event_type": "delay",
                    "severity": "high",
                    "description": "Train delayed by 120 minutes",
                    "delay_minutes": 120
                },
                {
                    "event_id": "EVT-002",
                    "event_type": "weather_alert",
                    "severity": "high",
                    "description": "Heavy rain detected",
                    "weather_condition": "heavy_rain"
                },
                {
                    "event_id": "EVT-003",
                    "event_type": "traffic_disruption",
                    "severity": "medium",
                    "description": "Heavy traffic detected"
                }
            ]
        }

        response = client.post("/agent/replan", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["trip_id"], "TRIP001")
        self.assertEqual(data["analysis"]["disruption_count"], 3)
        self.assertEqual(data["analysis"]["highest_severity"], "high")
        self.assertTrue(data["validation"]["valid"])
        self.assertTrue(data["validation"]["budget_check"])

    def test_budget_constraint_validation_failure(self):
        trip = TripPayload(
            trip_id="TRIP_LOW_BUDGET",
            source="Mumbai",
            destination="Pune",
            travel_mode="bus",
            departure_time="2026-09-21T09:00:00",
            budget=1000.0,
            preferences="cheapest"
        )
        expensive_itin = {
            "total_cost": 2500.0,
            "estimated_duration_minutes": 180,
            "transport_mode": "bus",
            "source": "Mumbai",
            "destination": "Pune"
        }
        res = validate_replanned_itinerary(trip, expensive_itin)
        self.assertFalse(res.valid)
        self.assertFalse(res.budget_check)
        self.assertTrue(any("exceeds trip budget" in issue for issue in res.issues))

    def test_booking_preservation_constraint(self):
        trip = TripPayload(
            trip_id="TRIP_BOOKING",
            source="Delhi",
            destination="Jaipur",
            travel_mode="train",
            departure_time="2026-09-22T07:00:00",
            budget=10000.0,
            preferences="comfortable",
            bookings=[{"name": "Hotel Taj", "confirmed": True}]
        )
        invalid_itin = {
            "total_cost": 3000.0,
            "estimated_duration_minutes": 300,
            "transport_mode": "train",
            "source": "Delhi",
            "destination": "Jaipur",
            "removed_bookings": ["Hotel Taj"]
        }
        res = check_constraints(trip, invalid_itin)
        self.assertFalse(res.valid)
        self.assertFalse(res.booking_check)

    def test_llm_fallback_when_unconfigured(self):
        # Force unset API keys for test
        os.environ.pop("LLM_API_KEY", None)
        os.environ.pop("OPENROUTER_API_KEY", None)

        trip = TripPayload(
            trip_id="TRIP_FALLBACK",
            source="Bengaluru",
            destination="Goa",
            travel_mode="train",
            departure_time="2026-09-20T08:00:00",
            budget=15000.0,
            preferences="fastest route"
        )
        disruptions = [
            DisruptionItemPayload(event_type="delay", delay_minutes=120, description="120m delay")
        ]
        analysis = analyze_disruptions(disruptions)
        orig_itin = {"status": "original"}

        result = call_llm_replanner(trip, disruptions, analysis, orig_itin)
        self.assertEqual(result["status"], "fallback")
        self.assertIn("fallback_reason", result)
        self.assertGreater(result["total_cost"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
