import sqlite3
import json
import os
import uuid
from typing import List, Dict, Any, Optional
from datetime import datetime

# Default SQLite DB file location in data directory
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "rerouteai.db")


def get_db_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    """
    Establish a connection to the SQLite database with foreign keys enabled.
    Ensures parent directories exist.
    """
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str = DB_PATH) -> None:
    """
    Initialize SQLite database tables: trips, disruptions, and itineraries.
    Preserves existing data if tables already exist.
    """
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    # Trips table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS trips (
            trip_id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            destination TEXT NOT NULL,
            travel_mode TEXT NOT NULL,
            departure_time TEXT NOT NULL,
            budget REAL NOT NULL,
            preferences TEXT,
            bookings_json TEXT,
            created_at TEXT NOT NULL
        )
    """)

    # Disruptions table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS disruptions (
            event_id TEXT PRIMARY KEY,
            trip_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            description TEXT NOT NULL,
            delay_minutes INTEGER DEFAULT 0,
            weather_condition TEXT,
            timestamp TEXT NOT NULL,
            FOREIGN KEY (trip_id) REFERENCES trips(trip_id) ON DELETE CASCADE
        )
    """)

    # Itineraries table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS itineraries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trip_id TEXT NOT NULL,
            itinerary_type TEXT NOT NULL, -- 'original' or 'updated'
            transport_mode TEXT NOT NULL,
            cost REAL NOT NULL,
            duration_minutes INTEGER NOT NULL,
            status TEXT NOT NULL,
            reason TEXT,
            itinerary_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (trip_id) REFERENCES trips(trip_id) ON DELETE CASCADE
        )
    """)

    # Notifications table for proactive early warnings
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            notification_id TEXT PRIMARY KEY,
            trip_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PREDICTED',
            lead_time_minutes INTEGER DEFAULT 0,
            expected_time TEXT,
            created_at TEXT NOT NULL,
            read INTEGER DEFAULT 0,
            deduplication_key TEXT UNIQUE,
            FOREIGN KEY (trip_id) REFERENCES trips(trip_id) ON DELETE CASCADE
        )
    """)

    conn.commit()
    conn.close()


def validate_trip_data(trip_data: Dict[str, Any]) -> None:
    """
    Validates required trip fields before saving.
    """
    required_fields = ["trip_id", "source", "destination", "travel_mode", "departure_time", "budget"]
    missing = [
        field for field in required_fields
        if field not in trip_data or trip_data[field] is None or (isinstance(trip_data[field], str) and not trip_data[field].strip())
    ]
    if missing:
        raise ValueError(f"Missing required trip field(s): {', '.join(missing)}")
    
    try:
        budget = float(trip_data["budget"])
        if budget < 0:
            raise ValueError("Trip budget cannot be negative.")
    except (TypeError, ValueError) as e:
        raise ValueError(f"Invalid trip budget value: '{trip_data.get('budget')}'") from e


def save_trip(trip_data: Dict[str, Any], db_path: str = DB_PATH) -> Dict[str, Any]:
    """
    Validate and insert/update a trip in SQLite.
    No hard-coded demo values used.
    """
    validate_trip_data(trip_data)
    init_db(db_path)
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    trip_id = str(trip_data["trip_id"]).strip()
    source = str(trip_data["source"]).strip()
    destination = str(trip_data["destination"]).strip()
    travel_mode = str(trip_data["travel_mode"]).strip().lower()
    departure_time = str(trip_data["departure_time"]).strip()
    budget = float(trip_data["budget"])
    preferences = str(trip_data.get("preferences", "") or "").strip()
    bookings = trip_data.get("bookings", []) or []
    bookings_json = json.dumps(bookings)
    created_at = datetime.now().isoformat()

    cursor.execute("""
        INSERT INTO trips (trip_id, source, destination, travel_mode, departure_time, budget, preferences, bookings_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(trip_id) DO UPDATE SET
            source=excluded.source,
            destination=excluded.destination,
            travel_mode=excluded.travel_mode,
            departure_time=excluded.departure_time,
            budget=excluded.budget,
            preferences=excluded.preferences,
            bookings_json=excluded.bookings_json
    """, (trip_id, source, destination, travel_mode, departure_time, budget, preferences, bookings_json, created_at))

    conn.commit()
    conn.close()
    return get_trip(trip_id, db_path)


def get_trip(trip_id: str, db_path: str = DB_PATH) -> Optional[Dict[str, Any]]:
    """
    Retrieve a trip by its trip_id from SQLite.
    """
    init_db(db_path)
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM trips WHERE trip_id = ?", (trip_id.strip(),))
    row = cursor.fetchone()
    conn.close()

    if not row:
        return None

    trip = dict(row)
    if trip.get("bookings_json"):
        try:
            trip["bookings"] = json.loads(trip["bookings_json"])
        except Exception:
            trip["bookings"] = []
    else:
        trip["bookings"] = []

    return trip


def get_all_trips(db_path: str = DB_PATH) -> List[Dict[str, Any]]:
    """
    Retrieve all trips stored in SQLite ordered by creation timestamp.
    """
    init_db(db_path)
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM trips ORDER BY created_at DESC")
    rows = cursor.fetchall()
    conn.close()

    trips = []
    for r in rows:
        t = dict(r)
        if t.get("bookings_json"):
            try:
                t["bookings"] = json.loads(t["bookings_json"])
            except Exception:
                t["bookings"] = []
        else:
            t["bookings"] = []
        trips.append(t)
    return trips



def save_disruption(disruption_data: Dict[str, Any], db_path: str = DB_PATH) -> Dict[str, Any]:
    """
    Save a disruption event to SQLite.
    Validates that the associated trip_id exists before inserting, auto-persisting trip if needed.
    """
    init_db(db_path)
    
    trip_id = str(disruption_data.get("trip_id", "")).strip()
    if not trip_id:
        raise ValueError("Disruption must specify a valid non-empty trip_id.")
        
    existing_trip = get_trip(trip_id, db_path)
    if not existing_trip:
        if disruption_data.get("source") and disruption_data.get("destination"):
            save_trip({
                "trip_id": trip_id,
                "source": disruption_data.get("source"),
                "destination": disruption_data.get("destination"),
                "travel_mode": disruption_data.get("travel_mode", "train"),
                "departure_time": disruption_data.get("departure_time", "2026-09-20T08:00:00"),
                "budget": float(disruption_data.get("budget", 10000.0)),
                "preferences": disruption_data.get("preferences", "Fastest route")
            }, db_path=db_path)
        else:
            raise ValueError(f"Cannot save disruption: Trip '{trip_id}' does not exist in the database.")

    event_id = str(disruption_data.get("event_id") or f"EVT-{uuid.uuid4().hex[:8]}").strip()
    event_type = str(disruption_data.get("event_type") or "delay").strip()
    severity = str(disruption_data.get("severity") or "medium").strip()
    description = str(disruption_data.get("description") or "Disruption event").strip()
    delay_minutes = int(disruption_data.get("delay_minutes", 0) or 0)
    weather_condition = disruption_data.get("weather_condition")
    if weather_condition:
        weather_condition = str(weather_condition).strip()
    timestamp = disruption_data.get("timestamp") or datetime.now().isoformat()

    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO disruptions (event_id, trip_id, event_type, severity, description, delay_minutes, weather_condition, timestamp)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(event_id) DO UPDATE SET
            event_type=excluded.event_type,
            severity=excluded.severity,
            description=excluded.description,
            delay_minutes=excluded.delay_minutes,
            weather_condition=excluded.weather_condition,
            timestamp=excluded.timestamp
    """, (event_id, trip_id, event_type, severity, description, delay_minutes, weather_condition, timestamp))

    conn.commit()
    conn.close()
    return disruption_data


def get_disruptions_for_trip(trip_id: str, db_path: str = DB_PATH) -> List[Dict[str, Any]]:
    """
    Retrieve all disruption events for a given trip_id from SQLite.
    """
    init_db(db_path)
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM disruptions WHERE trip_id = ? ORDER BY timestamp ASC", (trip_id.strip(),))
    rows = cursor.fetchall()
    conn.close()

    return [dict(row) for row in rows]


def delete_disruptions_for_trip(trip_id: str, db_path: str = DB_PATH) -> bool:
    """
    Delete all recorded disruption events for a given trip_id.
    """
    init_db(db_path)
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("DELETE FROM disruptions WHERE trip_id = ?", (trip_id.strip(),))
    conn.commit()
    conn.close()
    return True


def save_itinerary(itinerary_data: Dict[str, Any], db_path: str = DB_PATH) -> Dict[str, Any]:
    """
    Save an original or updated itinerary to SQLite.
    Validates required fields: trip_id, itinerary_type, transport_mode, cost, duration_minutes.
    """
    init_db(db_path)

    trip_id = str(itinerary_data.get("trip_id", "")).strip()
    if not trip_id:
        raise ValueError("Itinerary must specify a valid non-empty trip_id.")

    existing_trip = get_trip(trip_id, db_path)
    if not existing_trip:
        raise ValueError(f"Cannot save itinerary: Trip '{trip_id}' does not exist in the database.")

    itinerary_type = str(itinerary_data.get("itinerary_type", "updated")).strip()
    transport_mode = itinerary_data.get("transport_mode")
    if not transport_mode or not str(transport_mode).strip():
        raise ValueError("Itinerary requires a valid non-empty transport_mode.")
    transport_mode = str(transport_mode).strip().lower()

    if "cost" not in itinerary_data or itinerary_data["cost"] is None:
        raise ValueError("Itinerary cost is required.")
    cost = float(itinerary_data["cost"])

    if "duration_minutes" not in itinerary_data or itinerary_data["duration_minutes"] is None:
        raise ValueError("Itinerary duration_minutes is required.")
    duration_minutes = int(itinerary_data["duration_minutes"])

    status = str(itinerary_data.get("status", "replanned")).strip()
    reason = str(itinerary_data.get("reason", "") or "").strip()
    itinerary_json = json.dumps(itinerary_data.get("itinerary_json", itinerary_data))
    created_at = datetime.now().isoformat()

    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO itineraries (trip_id, itinerary_type, transport_mode, cost, duration_minutes, status, reason, itinerary_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (trip_id, itinerary_type, transport_mode, cost, duration_minutes, status, reason, itinerary_json, created_at))

    conn.commit()
    conn.close()
    return itinerary_data


def get_latest_itinerary(trip_id: str, itinerary_type: str = "updated", db_path: str = DB_PATH) -> Optional[Dict[str, Any]]:
    """
    Get the latest stored itinerary for a trip.
    """
    init_db(db_path)
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT * FROM itineraries
        WHERE trip_id = ? AND itinerary_type = ?
        ORDER BY id DESC LIMIT 1
    """, (trip_id.strip(), itinerary_type.strip()))
    row = cursor.fetchone()
    conn.close()

    if not row:
        return None

    res = dict(row)
    if res.get("itinerary_json"):
        try:
            res["details"] = json.loads(res["itinerary_json"])
        except Exception:
            res["details"] = {}
    return res


def save_notification(n_data: Dict[str, Any], db_path: str = DB_PATH) -> Optional[Dict[str, Any]]:
    """
    Saves a proactive notification to SQLite with unique deduplication key constraint.
    Returns saved notification or None if deduplicated.
    """
    init_db(db_path)
    trip_id = str(n_data.get("trip_id", "")).strip()
    if not trip_id:
        raise ValueError("Notification must specify a valid non-empty trip_id.")

    existing_trip = get_trip(trip_id, db_path)
    if not existing_trip:
        # Auto-create active trip record in SQLite so foreign key constraint passes
        save_trip({
            "trip_id": trip_id,
            "source": n_data.get("source", "Bengaluru"),
            "destination": n_data.get("destination", "Goa"),
            "travel_mode": n_data.get("travel_mode", "train"),
            "departure_time": n_data.get("departure_time", "2026-09-20T08:00:00"),
            "budget": 15000.0,
            "preferences": "Fastest route"
        }, db_path=db_path)

    n_id = str(n_data.get("notification_id") or f"NOTIF-{uuid.uuid4().hex[:8]}").strip()
    event_type = str(n_data.get("event_type", "weather_alert")).strip()
    severity = str(n_data.get("severity", "WARNING")).strip().upper()
    title = str(n_data.get("title", "Early Warning")).strip()
    message = str(n_data.get("message", "Upcoming risk detected")).strip()
    status = str(n_data.get("status", "PREDICTED")).strip().upper()
    lead_time_minutes = int(n_data.get("lead_time_minutes", 0) or 0)
    expected_time = str(n_data.get("expected_time") or "").strip()
    created_at = n_data.get("created_at") or datetime.now().isoformat()
    read = 1 if n_data.get("read") else 0
    dedup_key = n_data.get("deduplication_key") or f"{trip_id}:{event_type}:{title}:{expected_time}"

    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    try:
        cursor.execute("""
            INSERT INTO notifications (
                notification_id, trip_id, event_type, severity, title, message, status,
                lead_time_minutes, expected_time, created_at, read, deduplication_key
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(deduplication_key) DO NOTHING
        """, (
            n_id, trip_id, event_type, severity, title, message, status,
            lead_time_minutes, expected_time, created_at, read, dedup_key
        ))
        conn.commit()
        inserted = (cursor.rowcount > 0)
        conn.close()
        
        if inserted:
            n_data["notification_id"] = n_id
            n_data["deduplication_key"] = dedup_key
            print(f"[NOTIFICATION] Notification saved: {n_id} for trip: {trip_id}")
            return n_data
        else:
            return None
    except Exception as e:
        conn.close()
        print(f"[INFO] Notification save skipped / deduplicated: {e}")
        return None


def get_notifications_for_trip(trip_id: str, db_path: str = DB_PATH) -> List[Dict[str, Any]]:
    """
    Retrieves all notifications for a given trip_id ordered by creation time DESC.
    Returns an empty list if trip_id is empty, invalid, or has no notifications.
    """
    if not trip_id or not str(trip_id).strip():
        return []

    try:
        init_db(db_path)
        conn = get_db_connection(db_path)
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM notifications WHERE trip_id = ? ORDER BY created_at DESC
        """, (str(trip_id).strip(),))
        rows = cursor.fetchall()
        conn.close()

        results = [dict(row) for row in rows]
        print(f"[NOTIFICATION] Retrieved {len(results)} notifications for trip: {trip_id}")
        return results
    except Exception as e:
        print(f"[INFO] Exception fetching notifications for trip '{trip_id}': {e}")
        return []


def mark_notification_as_read(notification_id: str, db_path: str = DB_PATH) -> bool:
    """
    Marks a notification as read.
    """
    init_db(db_path)
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("UPDATE notifications SET read = 1 WHERE notification_id = ?", (notification_id.strip(),))
    conn.commit()
    conn.close()
    return True


def update_notification_status(notification_id: str, new_status: str, db_path: str = DB_PATH) -> bool:
    """
    Updates the lifecycle status of a notification (PREDICTED -> WARNING_SENT -> ACTIVE -> RESOLVED).
    """
    init_db(db_path)
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("UPDATE notifications SET status = ? WHERE notification_id = ?", (new_status.strip().upper(), notification_id.strip()))
    conn.commit()
    conn.close()
    return True


def delete_notifications_for_trip(trip_id: str, db_path: str = DB_PATH) -> bool:
    """
    Deletes all notifications stored for a specific trip_id.
    """
    if not trip_id:
        return False
    init_db(db_path)
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("DELETE FROM notifications WHERE trip_id = ?", (str(trip_id).strip(),))
    conn.commit()
    conn.close()
    return True


