import os
import sys
import unittest
import tempfile
import sqlite3
from datetime import datetime

# Add root directory and events_api to sys.path
events_api_dir = os.path.abspath(os.path.dirname(__file__))
root_dir = os.path.abspath(os.path.join(events_api_dir, ".."))
if events_api_dir not in sys.path:
    sys.path.insert(0, events_api_dir)
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from database.sqlite_db import (
    init_db,
    save_trip,
    get_trip,
    save_disruption,
    get_notifications_for_trip,
    mark_notification_as_read,
    update_notification_status,
    save_notification
)
from events_api.services.notification_service import (
    evaluate_proactive_risks,
    send_push_notification
)


class TestProactiveNotificationSystem(unittest.TestCase):
    def setUp(self):
        # Create a temporary database for test isolation
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(self.db_fd)
        init_db(self.db_path)

        # Base sample active trip
        self.sample_trip = {
            "trip_id": "TRIP_TEST_001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "train",
            "departure_time": "2026-09-20T08:00:00",
            "budget": 15000.0,
            "preferences": "Fastest route"
        }
        save_trip(self.sample_trip, db_path=self.db_path)

    def tearDown(self):
        if os.path.exists(self.db_path):
            try:
                os.remove(self.db_path)
            except Exception:
                pass

    def test_01_no_disruption_no_notification(self):
        """1. No disruption -> no notification"""
        notifications = evaluate_proactive_risks(
            self.sample_trip,
            forecast_weather="clear",
            predicted_delay=0,
            simulated_traffic="clear",
            db_path=self.db_path
        )
        self.assertEqual(len(notifications), 0)

    def test_02_heavy_rain_forecast_warning_notification(self):
        """2. Heavy rain forecast -> warning notification"""
        notifications = evaluate_proactive_risks(
            self.sample_trip,
            forecast_weather="heavy_rain",
            db_path=self.db_path
        )
        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0]["severity"], "high")
        self.assertIn("Heavy Rain Expected", notifications[0]["title"])

    def test_03_thunderstorm_forecast_high_severity_warning(self):
        """3. Thunderstorm forecast -> high severity warning"""
        notifications = evaluate_proactive_risks(
            self.sample_trip,
            forecast_weather="thunderstorm",
            db_path=self.db_path
        )
        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0]["severity"], "high")
        self.assertIn("Thunderstorm", notifications[0]["title"])

    def test_04_storm_forecast_high_severity_warning(self):
        """4. Storm forecast -> high severity warning"""
        notifications = evaluate_proactive_risks(
            self.sample_trip,
            forecast_weather="storm",
            db_path=self.db_path
        )
        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0]["severity"], "high")

    def test_05_predicted_delay_over_30_mins_medium_warning(self):
        """5. Predicted delay > 30 minutes -> medium warning"""
        notifications = evaluate_proactive_risks(
            self.sample_trip,
            predicted_delay=45,
            db_path=self.db_path
        )
        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0]["severity"], "medium")
        self.assertIn("45 minutes", notifications[0]["message"])

    def test_06_predicted_delay_gte_120_mins_high_warning(self):
        """6. Predicted delay >= 120 minutes -> high warning"""
        notifications = evaluate_proactive_risks(
            self.sample_trip,
            predicted_delay=120,
            db_path=self.db_path
        )
        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0]["severity"], "high")
        self.assertIn("Major", notifications[0]["title"])

    def test_07_train_cancellation_critical_notification(self):
        """7. Train cancellation -> critical notification"""
        save_disruption({
            "event_id": "DISR_TRAIN_01",
            "trip_id": self.sample_trip["trip_id"],
            "event_type": "cancellation",
            "severity": "critical",
            "description": "Scheduled train cancelled",
            "delay_minutes": 0,
            "timestamp": datetime.now().isoformat()
        }, db_path=self.db_path)

        notifications = evaluate_proactive_risks(
            self.sample_trip,
            db_path=self.db_path
        )
        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0]["severity"], "critical")
        self.assertIn("Train Cancellation", notifications[0]["title"])

    def test_08_bus_cancellation_critical_notification(self):
        """8. Bus cancellation -> critical notification"""
        bus_trip = dict(self.sample_trip)
        bus_trip["travel_mode"] = "bus"
        save_trip(bus_trip, db_path=self.db_path)

        save_disruption({
            "event_id": "DISR_BUS_01",
            "trip_id": bus_trip["trip_id"],
            "event_type": "cancellation",
            "severity": "critical",
            "description": "Intercity bus cancelled",
            "delay_minutes": 0,
            "timestamp": datetime.now().isoformat()
        }, db_path=self.db_path)

        notifications = evaluate_proactive_risks(
            bus_trip,
            db_path=self.db_path
        )
        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0]["severity"], "critical")
        self.assertIn("Bus Cancellation", notifications[0]["title"])

    def test_09_flight_cancellation_critical_notification(self):
        """9. Flight cancellation -> critical notification"""
        flight_trip = dict(self.sample_trip)
        flight_trip["travel_mode"] = "flight"
        save_trip(flight_trip, db_path=self.db_path)

        save_disruption({
            "event_id": "DISR_FLIGHT_01",
            "trip_id": flight_trip["trip_id"],
            "event_type": "cancellation",
            "severity": "critical",
            "description": "Connecting flight cancelled",
            "delay_minutes": 0,
            "timestamp": datetime.now().isoformat()
        }, db_path=self.db_path)

        notifications = evaluate_proactive_risks(
            flight_trip,
            db_path=self.db_path
        )
        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0]["severity"], "critical")
        self.assertIn("Flight Cancellation", notifications[0]["title"])

    def test_10_heavy_traffic_medium_warning(self):
        """10. Heavy traffic -> medium warning"""
        notifications = evaluate_proactive_risks(
            self.sample_trip,
            simulated_traffic="heavy traffic",
            db_path=self.db_path
        )
        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0]["severity"], "medium")
        self.assertIn("Traffic", notifications[0]["title"])

    def test_11_multiple_upcoming_disruptions(self):
        """11. Multiple upcoming disruptions -> multiple notifications"""
        notifications = evaluate_proactive_risks(
            self.sample_trip,
            forecast_weather="heavy_rain",
            predicted_delay=60,
            simulated_traffic="heavy traffic",
            db_path=self.db_path
        )
        self.assertGreaterEqual(len(notifications), 3)

    def test_12_same_disruption_repeated_no_duplicate(self):
        """12. Same disruption repeated -> no duplicate notification"""
        # First evaluation creates 1 notification
        notifs_1 = evaluate_proactive_risks(
            self.sample_trip,
            forecast_weather="heavy_rain",
            db_path=self.db_path
        )
        self.assertEqual(len(notifs_1), 1)

        # Second evaluation with same conditions should create 0 new notifications
        notifs_2 = evaluate_proactive_risks(
            self.sample_trip,
            forecast_weather="heavy_rain",
            db_path=self.db_path
        )
        self.assertEqual(len(notifs_2), 0)

        # Total notifications in DB remains 1
        all_notifs = get_notifications_for_trip(self.sample_trip["trip_id"], db_path=self.db_path)
        self.assertEqual(len(all_notifs), 1)

    def test_13_different_trips_notifications_isolated(self):
        """13. Different trips -> notifications remain isolated"""
        trip_2 = {
            "trip_id": "TRIP_TEST_002",
            "source": "Mumbai",
            "destination": "Delhi",
            "travel_mode": "flight",
            "departure_time": "2026-09-21T10:00:00",
            "budget": 20000.0,
            "preferences": "Fastest route"
        }
        save_trip(trip_2, db_path=self.db_path)

        evaluate_proactive_risks(self.sample_trip, forecast_weather="heavy_rain", db_path=self.db_path)
        evaluate_proactive_risks(trip_2, predicted_delay=90, db_path=self.db_path)

        notifs_1 = get_notifications_for_trip(self.sample_trip["trip_id"], db_path=self.db_path)
        notifs_2 = get_notifications_for_trip(trip_2["trip_id"], db_path=self.db_path)

        self.assertEqual(len(notifs_1), 1)
        self.assertEqual(len(notifs_2), 1)
        self.assertIn("Bengaluru", notifs_1[0]["message"])
        self.assertIn("Mumbai", notifs_2[0]["message"])

    def test_14_active_trip_consistency(self):
        """14. Active trip consistency"""
        notifs = evaluate_proactive_risks(
            self.sample_trip,
            forecast_weather="heavy_rain",
            db_path=self.db_path
        )
        self.assertEqual(notifs[0]["trip_id"], self.sample_trip["trip_id"])

    def test_15_missing_push_credentials_fallback(self):
        """15. Missing push credentials -> application continues using fallback"""
        # Ensure VAPID keys are unset in environment
        old_pub = os.environ.pop("VAPID_PUBLIC_KEY", None)
        old_priv = os.environ.pop("VAPID_PRIVATE_KEY", None)

        result = send_push_notification(
            title="Test Missing VAPID",
            message="Fallback verification",
            data={"test": True}
        )

        self.assertEqual(result["provider"], "in_app_fallback")
        self.assertFalse(result["delivered"])

        # Restore keys if present
        if old_pub:
            os.environ["VAPID_PUBLIC_KEY"] = old_pub
        if old_priv:
            os.environ["VAPID_PRIVATE_KEY"] = old_priv

    def test_16_invalid_trip_clean_error(self):
        """16. Invalid trip -> clean handling without crash"""
        invalid_trip = {"trip_id": "", "source": "", "destination": ""}
        notifications = evaluate_proactive_risks(invalid_trip, db_path=self.db_path)
        self.assertEqual(len(notifications), 0)

    def test_17_notification_sent_only_before_departure(self):
        """17. Notification sent before/when relevant to departure"""
        notifs = evaluate_proactive_risks(
            self.sample_trip,
            forecast_weather="heavy_rain",
            lead_time_minutes=45,
            db_path=self.db_path
        )
        self.assertEqual(len(notifs), 1)
        self.assertIn("45", notifs[0]["message"])

    def test_18_resolved_disruption_status_update(self):
        """18. Resolved disruption -> notification status updates correctly"""
        notifs = evaluate_proactive_risks(
            self.sample_trip,
            forecast_weather="heavy_rain",
            db_path=self.db_path
        )
        notif_id = notifs[0]["notification_id"]

        success = update_notification_status(notif_id, "RESOLVED", db_path=self.db_path)
        self.assertTrue(success)

        updated_notifs = get_notifications_for_trip(self.sample_trip["trip_id"], db_path=self.db_path)
        self.assertEqual(updated_notifs[0]["status"], "RESOLVED")

    def test_19_complete_trip001_120m_delay_end_to_end(self):
        """19. End-to-end TRIP001 120 min delay early warning test without VAPID requirement"""
        trip_001 = {
            "trip_id": "TRIP001",
            "source": "Bengaluru",
            "destination": "Goa",
            "travel_mode": "train",
            "departure_time": "2026-09-20T08:00:00",
            "budget": 15000.0,
            "preferences": "Fastest route"
        }
        save_trip(trip_001, db_path=self.db_path)

        # 1. Trigger delay = 120 minutes condition
        created = evaluate_proactive_risks(
            trip_001,
            predicted_delay=120,
            db_path=self.db_path
        )
        self.assertGreaterEqual(len(created), 1)

        # 2. Verify notification stored in SQLite
        retrieved = get_notifications_for_trip("TRIP001", db_path=self.db_path)
        self.assertGreaterEqual(len(retrieved), 1)

        notif = retrieved[0]
        # 3. Verify notification details and impact explanation
        self.assertEqual(notif["trip_id"], "TRIP001")
        self.assertIn(str(notif["severity"]).lower(), ["high", "critical", "warning"])
        self.assertIn("Delay", notif["title"])
        self.assertIn("120", notif["message"])
        self.assertIn("Bengaluru", notif["message"])
        self.assertIn("Goa", notif["message"])

        # 4. Verify in-app fallback works when VAPID keys absent
        push_res = send_push_notification(notif["title"], notif["message"])
        self.assertEqual(push_res["provider"], "in_app_fallback")
        self.assertFalse(push_res["delivered"])


if __name__ == "__main__":
    unittest.main()
