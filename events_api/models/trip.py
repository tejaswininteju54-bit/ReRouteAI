from pydantic import BaseModel, Field, field_validator
from typing import Optional, Literal


class Trip(BaseModel):
    """
    Pydantic model representing user trip information.
    """
    trip_id: str = Field(..., description="Unique identifier for the trip", example="TRIP001")
    source: str = Field(..., description="Starting location of the trip", example="Bengaluru")
    destination: str = Field(..., description="Destination location of the trip", example="Goa")
    travel_mode: Literal["train", "bus", "flight"] = Field(
        ..., description="Mode of travel: train, bus, or flight", example="train"
    )
    departure_time: str = Field(
        ..., description="Scheduled departure time in ISO format", example="2026-09-20T08:00:00"
    )
    budget: float = Field(..., description="Total trip budget in INR", example=15000)
    preferences: Optional[str] = Field(
        None, description="User travel preferences", example="fastest route"
    )

    @field_validator("trip_id", "source", "destination")
    @classmethod
    def validate_non_empty_location(cls, v: str) -> str:
        if not isinstance(v, str) or not v or not v.strip():
            raise ValueError("Field cannot be empty.")
        return v.strip()

    @field_validator("budget")
    @classmethod
    def validate_positive_budget(cls, v: float) -> float:
        if v < 0:
            raise ValueError("Budget must be a non-negative number.")
        return v

