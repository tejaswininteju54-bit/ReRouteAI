import os
import tempfile
import unittest
from database.sqlite_db import (
    init_db,
    save_trip,
    get_trip,
    save_disruption,
    get_disruptions_for_trip,
    save_itinerary,
    get_latest_itinerary
)


class TestMember3Database(unittest.TestCase):

    def setUp(self):
        """Provides a temporary SQLite database for testing."""
        self.fd, self.temp_db_path = tempfile.mkstemp(suffix=".db")
        os.close(self.fd)
        init_db(self.temp_db_path)

    def tearDown(self):
        if os.path.exists(self.temp_db_path):
            try:
                os.remove(self.temp_db_path)
            except Exception:
                pass

    def test_save_and_get_arbitrary_trip(self):
        trip_data = {
            "trip_id": "TRIP_XYZ",
            "source": "Mumbai",
            "destination": "Delhi",
            "travel_mode": "flight",
            "departure_time": "2026-10-01T10:00:00",
            "budget": 20000.0,
            "preferences": "shortest duration",
            "bookings": [{"booking_id": "B101", "type": "flight", "details": "6E-123"}]
        }
        saved = save_trip(trip_data, db_path=self.temp_db_path)
        self.assertEqual(saved["trip_id"], "TRIP_XYZ")
        self.assertEqual(saved["source"], "Mumbai")
        self.assertEqual(saved["destination"], "Delhi")
        self.assertEqual(saved["travel_mode"], "flight")
        self.assertEqual(saved["budget"], 20000.0)
        self.assertEqual(saved["preferences"], "shortest duration")
        self.assertEqual(len(saved["bookings"]), 1)
        self.assertEqual(saved["bookings"][0]["booking_id"], "B101")

        retrieved = get_trip("TRIP_XYZ", db_path=self.temp_db_path)
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved["destination"], "Delhi")

    def test_save_trip_validation_failure(self):
        # Missing budget
        invalid_trip = {
            "trip_id": "TRIP_BAD",
            "source": "Mumbai",
            "destination": "Delhi",
            "travel_mode": "bus",
            "departure_time": "2026-10-01T10:00:00"
        }
        with self.assertRaises(ValueError):
            save_trip(invalid_trip, db_path=self.temp_db_path)

        # Negative budget
        invalid_budget = {
            "trip_id": "TRIP_BAD2",
            "source": "Mumbai",
            "destination": "Delhi",
            "travel_mode": "bus",
            "departure_time": "2026-10-01T10:00:00",
            "budget": -500
        }
        with self.assertRaises(ValueError):
            save_trip(invalid_budget, db_path=self.temp_db_path)

    def test_save_disruption_for_nonexistent_trip(self):
        disruption = {
            "event_id": "EVT-999",
            "trip_id": "NON_EXISTENT_TRIP",
            "event_type": "delay",
            "severity": "high",
            "description": "Bus delayed",
            "delay_minutes": 60
        }
        with self.assertRaises(ValueError) as ctx:
            save_disruption(disruption, db_path=self.temp_db_path)
        self.assertIn("does not exist in the database", str(ctx.exception))

    def test_save_disruption_and_retrieve_multiple(self):
        # First save a valid trip
        save_trip({
            "trip_id": "TRIP_MULTI",
            "source": "Kolkata",
            "destination": "Darjeeling",
            "travel_mode": "train",
            "departure_time": "2026-09-25T06:00:00",
            "budget": 8000,
            "preferences": "scenic route"
        }, db_path=self.temp_db_path)

        # Add 3 disruptions
        d1 = {
            "event_id": "EVT-1",
            "trip_id": "TRIP_MULTI",
            "event_type": "delay",
            "severity": "medium",
            "description": "Landslide delay 45 minutes",
            "delay_minutes": 45
        }
        d2 = {
            "event_id": "EVT-2",
            "trip_id": "TRIP_MULTI",
            "event_type": "weather_alert",
            "severity": "high",
            "description": "Heavy rainfall warning",
            "weather_condition": "heavy_rain"
        }
        d3 = {
            "event_id": "EVT-3",
            "trip_id": "TRIP_MULTI",
            "event_type": "traffic_disruption",
            "severity": "low",
            "description": "Road congestion"
        }

        save_disruption(d1, db_path=self.temp_db_path)
        save_disruption(d2, db_path=self.temp_db_path)
        save_disruption(d3, db_path=self.temp_db_path)

        disruptions = get_disruptions_for_trip("TRIP_MULTI", db_path=self.temp_db_path)
        self.assertEqual(len(disruptions), 3)
        event_ids = [d["event_id"] for d in disruptions]
        self.assertIn("EVT-1", event_ids)
        self.assertIn("EVT-2", event_ids)
        self.assertIn("EVT-3", event_ids)

    def test_save_and_retrieve_itineraries(self):
        save_trip({
            "trip_id": "TRIP_ITIN",
            "source": "Kochi",
            "destination": "Munnar",
            "travel_mode": "bus",
            "departure_time": "2026-11-01T07:00:00",
            "budget": 5000,
            "preferences": "cheapest"
        }, db_path=self.temp_db_path)

        itinerary_data = {
            "trip_id": "TRIP_ITIN",
            "itinerary_type": "updated",
            "transport_mode": "train",
            "cost": 3500.0,
            "duration_minutes": 240,
            "status": "replanned",
            "reason": "Bus service canceled due to roadwork",
            "itinerary_json": {"segments": [{"mode": "train", "cost": 3500.0}]}
        }
        save_itinerary(itinerary_data, db_path=self.temp_db_path)

        latest = get_latest_itinerary("TRIP_ITIN", itinerary_type="updated", db_path=self.temp_db_path)
        self.assertIsNotNone(latest)
        self.assertEqual(latest["transport_mode"], "train")
        self.assertEqual(latest["cost"], 3500.0)
        self.assertEqual(latest["duration_minutes"], 240)
        self.assertEqual(latest["details"]["segments"][0]["mode"], "train")


if __name__ == "__main__":
    unittest.main(verbosity=2)
