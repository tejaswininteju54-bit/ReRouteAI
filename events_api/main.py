import os
import sys
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from dotenv import load_dotenv

# Ensure local modules (models, services, routers) are importable
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

load_dotenv()

from routers.monitoring import router as monitoring_router
from routers.events import router as events_router

# Create FastAPI application instance
app = FastAPI(
    title="ReRouteAI - APIs & Events Service",
    description="Backend API and Disruption Event Management system for ReRouteAI hackathon project (Member 2).",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Enable CORS for frontend integration (Member 3)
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
    Global exception handler to ensure JSON error responses and prevent server crashes.
    """
    return JSONResponse(
        status_code=500,
        content={"success": False, "error": "Internal Server Error", "details": str(exc)},
    )


@app.get("/health", summary="Service Health Check")
def health_check():
    """
    Health check endpoint to verify service operational status.
    """
    return {
        "status": "healthy",
        "service": "ReRouteAI APIs and Events"
    }


# Include sub-routers
app.include_router(monitoring_router)
app.include_router(events_router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
