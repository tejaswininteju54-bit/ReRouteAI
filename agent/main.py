import os
import sys
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from dotenv import load_dotenv

# Ensure root directory modules (database, etc.) and local modules are importable
sys.path.insert(0, os.path.abspath(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

load_dotenv()

from agent.models import ReplanPayload, ReplanResponse
from agent.disruption_analyzer import analyze_disruptions
from agent.itinerary_generator import generate_original_itinerary
from agent.llm_client import call_llm_replanner
from agent.validator import validate_replanned_itinerary
from database.sqlite_db import save_trip, save_disruption, save_itinerary

app = FastAPI(
    title="ReRouteAI - AI Replanning Agent",
    description="Member 1 AI Agent Service responsible for disruption analysis, constraint checking, LLM replanning, and validation.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """
    Ensures JSON error responses and prevents server crashes.
    """
    return JSONResponse(
        status_code=500,
        content={"status": "error", "message": "Internal AI Agent Error", "details": str(exc)},
    )


@app.get("/health", summary="AI Agent Health Check")
def health_check():
    """
    Health check endpoint for AI Agent service.
    """
    return {
        "status": "healthy",
        "service": "ReRouteAI AI Agent",
        "role": "Member 1 — AI Agent"
    }


@app.post("/agent/replan", response_model=ReplanResponse, summary="Analyze disruptions and generate replanned itinerary")
def replan_trip(payload: ReplanPayload):
    """
    Primary Member 1 AI Agent endpoint.
    Receives combined trip and multi-disruption payload from Member 2 dispatch service,
    performs disruption impact analysis, constraint checking, LLM itinerary generation,
    validation, and database synchronization.
    """
    try:
        trip = payload.trip
        disruptions = payload.disruptions

        # 1. Disruption Analysis
        analysis = analyze_disruptions(disruptions)

        # 2. Generate Original Itinerary Representation
        original_itin = generate_original_itinerary(trip)

        # 3. LLM / Fallback Replanning
        updated_itin = call_llm_replanner(trip, disruptions, analysis, original_itin)

        # 4. Itinerary Validation
        validation = validate_replanned_itinerary(trip, updated_itin)

        # 5. Database Synchronization (Member 3 SQLite Persistence)
        try:
            # Sync trip
            trip_dict = trip.model_dump()
            save_trip(trip_dict)

            # Sync disruptions
            for d in disruptions:
                d_dict = d.model_dump()
                d_dict["trip_id"] = trip.trip_id
                save_disruption(d_dict)

            # Sync updated itinerary
            save_itinerary({
                "trip_id": trip.trip_id,
                "itinerary_type": "updated",
                "transport_mode": updated_itin.get("transport_mode", trip.travel_mode),
                "cost": updated_itin.get("total_cost", 0.0),
                "duration_minutes": updated_itin.get("estimated_duration_minutes", 0),
                "status": updated_itin.get("status", "replanned"),
                "reason": updated_itin.get("reason", analysis.summary),
                "itinerary_json": updated_itin
            })
        except Exception as db_err:
            print(f"[WARN] SQLite database sync warning in AI agent: {db_err}")

        return ReplanResponse(
            status="success",
            trip_id=trip.trip_id,
            analysis=analysis,
            original_itinerary=original_itin,
            updated_itinerary=updated_itin,
            validation=validation
        )

    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error processing AI replanning: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8001, reload=True)
