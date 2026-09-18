import os
import json
import httpx
from typing import Dict, Any, List, Optional, Tuple
from dotenv import load_dotenv

from agent.models import TripPayload, DisruptionItemPayload, DisruptionAnalysis
from agent.itinerary_generator import generate_updated_itinerary

load_dotenv()


def get_llm_credentials() -> Tuple[Optional[str], str, str]:
    """Retrieve LLM API key, model, and base URL from environment variables."""
    api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENROUTER_API_KEY") or os.getenv("OPENAI_API_KEY")
    model = os.getenv("LLM_MODEL", "openai/gpt-4o-mini")
    base_url = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
    return api_key, model, base_url


def call_llm_replanner(
    trip: TripPayload,
    disruptions: List[DisruptionItemPayload],
    analysis: DisruptionAnalysis,
    original_itinerary: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Attempts to call LLM for travel replanning.
    If LLM API key is absent, endpoint fails, times out, or returns invalid JSON,
    it gracefully falls back to deterministic fallback itinerary generation.
    """
    api_key, model, base_url = get_llm_credentials()

    # Deterministic Fallback if API key is not configured
    if not api_key or not api_key.strip():
        print("[INFO] LLM API key not found in env (LLM_API_KEY / OPENROUTER_API_KEY / OPENAI_API_KEY). Using deterministic AI Agent fallback logic.")
        fallback_itin = generate_updated_itinerary(trip, disruptions, analysis)
        fallback_itin["status"] = "fallback"
        fallback_itin["fallback_reason"] = "LLM API key unconfigured."
        return fallback_itin

    disruptions_text = json.dumps([d.model_dump() for d in disruptions], indent=2)

    prompt = f"""
You are ReRouteAI, an intelligent travel replanning AI agent.

TRIP DETAILS:
- Trip ID: {trip.trip_id}
- Source: {trip.source}
- Destination: {trip.destination}
- Current Travel Mode: {trip.travel_mode}
- Departure Time: {trip.departure_time}
- Budget: INR {trip.budget:,.2f}
- Preferences: {trip.preferences}
- Bookings: {json.dumps(trip.bookings)}

ACTIVE DISRUPTIONS:
{disruptions_text}

DISRUPTION ANALYSIS:
- Count: {analysis.disruption_count}
- Highest Severity: {analysis.highest_severity}
- Disruption Types: {', '.join(analysis.disruptions)}

ORIGINAL ITINERARY:
{json.dumps(original_itinerary, indent=2)}

TASK:
Generate an optimized, valid alternative itinerary that avoids all reported disruptions while respecting the user's budget (INR {trip.budget:,.2f}), preferences, and confirmed bookings.

Return ONLY a valid JSON object matching this exact format:
{{
    "status": "replanned",
    "reason": "Concise user-facing explanation of why replanning occurred",
    "transport_mode": "bus/train/flight",
    "source": "{trip.source}",
    "destination": "{trip.destination}",
    "departure_time": "ISO timestamp",
    "arrival_time": "ISO timestamp",
    "estimated_duration_minutes": integer,
    "total_cost": float,
    "segments": [
        {{
            "segment_id": 1,
            "mode": "bus/train/flight",
            "from": "{trip.source}",
            "to": "{trip.destination}",
            "departure": "ISO timestamp",
            "arrival": "ISO timestamp",
            "cost": float,
            "notes": "explanation of segment"
        }}
    ]
}}
"""

    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Content-Type": "application/json"
    }

    url = f"{base_url}/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.2
    }

    try:
        response = httpx.post(url, headers=headers, json=payload, timeout=10.0)
        if response.status_code in [200, 201]:
            resp_data = response.json()
            content = resp_data["choices"][0]["message"]["content"]
            # Clean codeblock formatting if returned by LLM
            content_clean = content.replace("```json", "").replace("```", "").strip()
            parsed_json = json.loads(content_clean)
            parsed_json["status"] = "replanned"
            return parsed_json
        else:
            print(f"[WARN] LLM API returned HTTP {response.status_code}: {response.text}")
    except Exception as exc:
        print(f"[WARN] Error connecting to LLM service: {exc}")

    # Fallback to deterministic replanner if LLM fails or returns invalid JSON
    print("[REPLAN] Executing deterministic AI Agent fallback itinerary generation.")
    fallback_itin = generate_updated_itinerary(trip, disruptions, analysis)
    fallback_itin["status"] = "fallback"
    fallback_itin["fallback_reason"] = "LLM execution failed or returned invalid response."
    return fallback_itin
