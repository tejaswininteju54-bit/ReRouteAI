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


def save_disruption(disruption_data: Dict[str, Any], db_path: str = DB_PATH) -> Dict[str, Any]:
    """
    Save a disruption event to SQLite.
    Validates that the associated trip_id exists before inserting.
    """
    init_db(db_path)
    
    trip_id = str(disruption_data.get("trip_id", "")).strip()
    if not trip_id:
        raise ValueError("Disruption must specify a valid non-empty trip_id.")
        
    existing_trip = get_trip(trip_id, db_path)
    if not existing_trip:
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

