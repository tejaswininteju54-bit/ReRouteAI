# ReRouteAI - APIs & Events Module (Member 2)

**ReRouteAI** is an Agentic AI-powered dynamic travel replanning system that monitors travel conditions, detects unexpected disruptions (bad weather, delays, cancellations, traffic), creates structured disruption events, and dispatches them to an AI Agent for automated itinerary replanning.

---

## 👨‍💻 Member 2 Responsibilities

In a 3-member team, I am **Member 2 – APIs & Events**.

### Core Responsibilities:
1. **Generic Disruption Handling**: Generic model supporting single or multiple disruptions per trip without hardcoded trip assumptions.
2. **Multiple Disruptions Storage & Dispatch**: Manage multiple disruption events per trip ID and aggregate them into a combined JSON payload via `POST /events/{trip_id}/dispatch`.
3. **AI Agent Integration Layer**: Transmission of single and multi-event payloads to Member 1's AI Agent endpoint (`AI_AGENT_URL`), with non-blocking graceful fallback when offline or unconfigured.
4. **Input Validation**: Pydantic validation enforcing non-empty identifiers, allowed travel modes (`train`, `bus`, `flight`), non-negative budget/delay values, valid disruption types (`delay`, `cancellation`, `weather_alert`, `traffic_disruption`), and normalized weather condition codes (`clear`, `cloudy`, `rain`, `heavy_rain`, `thunderstorm`, `storm`).
5. **UUID Event Identifiers**: Generate collision-free event identifiers using `EVT-xxxxxxxx` format.
6. **Severity Priority Rules**: Retain highest severity level (`critical` > `high` > `medium` > `low`) when multiple disruption conditions occur simultaneously.
7. **FastAPI Web Service**: Clean RESTful endpoints and interactive Swagger UI documentation.

---

## 📁 Project Structure

```
events_api/
│
├── main.py                    # FastAPI application entry point & CORS middleware
├── requirements.txt           # Python dependencies (fastapi, uvicorn, pydantic, httpx, etc.)
├── run_tests.py               # Complete test runner (18 test scenarios)
├── test_events_api.py         # Pytest test suite
├── .env.example               # Environment variables template
├── .env                       # Local environment configuration
│
├── models/                    # Pydantic data models & validation logic
│   ├── trip.py                # Trip model & non-empty string / budget validators
│   └── disruption.py          # DisruptionEvent, SimulationRequest & Detection models
│
├── services/                  # Business logic & integrations
│   ├── weather_service.py     # Weather API / simulation service
│   ├── maps_service.py        # Route & traffic API / simulation service
│   ├── travel_simulator.py    # Disruption detection & UUID simulation engine
│   └── event_service.py       # In-memory event registry & AI dispatch transmitter
│
├── routers/                   # FastAPI route modules
│   ├── monitoring.py          # Weather, route, and trip monitoring endpoints
│   └── events.py              # Disruption simulation, event registry & dispatch endpoints
│
└── README.md                  # Comprehensive module documentation and demo guide
```

---

## 🚀 Installation & Setup Guide (Windows / VS Code)

### Step 1: Open VS Code Terminal
Navigate to the module directory:

```powershell
cd c:\PROJECT\ReRouteAI\events_api
```

### Step 2: Create Virtual Environment
Create a clean Python virtual environment named `.venv`:

```powershell
python -m venv .venv
```

### Step 3: Activate Virtual Environment
On Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

*(If execution policy prevents script activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first).*

### Step 4: Install Dependencies
Install packages:

```powershell
pip install -r requirements.txt
```

---

## 🏃 Running the FastAPI Server

Start the Uvicorn dev server:

```powershell
uvicorn main:app --reload --port 8000
```

The service will start on `http://127.0.0.1:8000`.

---

## 📖 Interactive API Documentation (Swagger UI)

FastAPI automatically generates interactive documentation:

👉 **Swagger UI**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)  
👉 **ReDoc**: [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

---

## 🛠️ API Endpoints Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Service health check |
| `GET` | `/weather/{location}` | Fetch weather data (Real API or Simulation) |
| `GET` | `/route` | Get route, distance, duration & traffic details |
| `POST` | `/monitor-trip` | Monitor trip conditions and check for disruptions |
| `POST` | `/simulate-disruption` | Trigger disruption, create UUID event & dispatch single status |
| `GET` | `/events` | Get all recorded disruption events in memory |
| `GET` | `/events/{trip_id}` | Get all recorded disruption events for a specific trip ID |
| `POST` | `/events/{trip_id}/dispatch` | **NEW**: Collect all trip disruptions, build combined payload & dispatch to AI Agent |

---

## 💻 Sample Requests & Responses

### 1. Health Check (`GET /health`)
```json
{
  "status": "healthy",
  "service": "ReRouteAI APIs and Events"
}
```

### 2. Simulate Disruption (`POST /simulate-disruption`)
```bash
curl -X POST http://127.0.0.1:8000/simulate-disruption \
  -H "Content-Type: application/json" \
  -d '{
    "trip_id": "TRIP001",
    "source": "Bengaluru",
    "destination": "Goa",
    "travel_mode": "train",
    "departure_time": "2026-09-20T08:00:00",
    "budget": 15000,
    "preferences": "fastest route",
    "disruption_type": "delay",
    "delay_minutes": 120,
    "weather_condition": "heavy_rain"
  }'
```

### 3. Dispatch Multiple Disruptions (`POST /events/TRIP001/dispatch`)
```bash
curl -X POST http://127.0.0.1:8000/events/TRIP001/dispatch
```
**Response:**
```json
{
  "success": true,
  "trip_id": "TRIP001",
  "event_count": 3,
  "disruptions": [
    {
      "event_id": "EVT-a1b2c3d4",
      "trip_id": "TRIP001",
      "event_type": "delay",
      "severity": "high",
      "description": "Train delayed by 120 minutes due to heavy_rain.",
      "source": "Bengaluru",
      "destination": "Goa",
      "travel_mode": "train",
      "delay_minutes": 120,
      "weather_condition": "heavy_rain",
      "timestamp": "2026-09-16T12:00:00.000Z"
    },
    {
      "event_id": "EVT-e5f6g7h8",
      "trip_id": "TRIP001",
      "event_type": "weather_alert",
      "severity": "high",
      "description": "Severe weather alert (heavy_rain) issued for route from Bengaluru to Goa.",
      "source": "Bengaluru",
      "destination": "Goa",
      "travel_mode": "train",
      "delay_minutes": 90,
      "weather_condition": "heavy_rain",
      "timestamp": "2026-09-16T12:01:00.000Z"
    },
    {
      "event_id": "EVT-i9j0k1l2",
      "trip_id": "TRIP001",
      "event_type": "traffic_disruption",
      "severity": "medium",
      "description": "Heavy traffic congestion reported between Bengaluru and Goa, causing 60 min delay.",
      "source": "Bengaluru",
      "destination": "Goa",
      "travel_mode": "train",
      "delay_minutes": 60,
      "weather_condition": null,
      "timestamp": "2026-09-16T12:02:00.000Z"
    }
  ],
  "ai_status": {
    "status": "event_ready_for_ai",
    "mode": "simulated",
    "message": "Combined 3 disruption event(s) for trip TRIP001. Payload ready for AI processing.",
    "combined_payload": {
      "trip": {
        "trip_id": "TRIP001",
        "source": "Bengaluru",
        "destination": "Goa",
        "travel_mode": "train"
      },
      "disruptions": [ ... ]
    }
  }
}
```

---

## 🤝 AI Agent Integration

Set environment variable in `.env`:

```env
AI_AGENT_URL=http://localhost:8001/analyze-disruption
```

- **Live Mode**: If `AI_AGENT_URL` is set, `httpx` posts the combined payload to Member 1's AI Agent.
- **Offline / Simulated Mode**: If `AI_AGENT_URL` is unset or offline, the API returns `status: "event_ready_for_ai"` without crashing.

---

## 🧪 Testing

Run the full test suite covering all 18 test scenarios:

```powershell
python run_tests.py
```

---

## 🎭 Hackathon Demo Steps (Swagger UI)

Open `http://127.0.0.1:8000/docs` in your browser:

1. **Trip**: Bengaluru → Goa, Mode: `train`, Budget: `₹15,000`, Preference: `fastest route`.
2. **First Disruption**: `POST /simulate-disruption` with `"trip_id": "TRIP001"`, `"disruption_type": "delay"`, `"delay_minutes": 120`.
3. **Second Disruption**: `POST /simulate-disruption` with `"trip_id": "TRIP001"`, `"disruption_type": "weather_alert"`, `"weather_condition": "heavy_rain"`.
4. **Third Disruption**: `POST /simulate-disruption` with `"trip_id": "TRIP001"`, `"disruption_type": "traffic_disruption"`.
5. **Verify All Events**: `GET /events/TRIP001` (Returns array containing all 3 recorded events).
6. **Dispatch to AI**: `POST /events/TRIP001/dispatch` (Produces single combined JSON payload containing all disruptions and sends to AI Agent).
