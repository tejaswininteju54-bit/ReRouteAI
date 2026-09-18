from pydantic import BaseModel, Field, field_validator
from typing import Optional, Literal

VALID_WEATHER_CONDITIONS = {"clear", "cloudy", "rain", "heavy_rain", "thunderstorm", "storm"}


class DisruptionEvent(BaseModel):
    """
    Pydantic model representing a structured disruption event.
    """
    event_id: str = Field(..., description="Unique event ID", example="EVT-1a2b3c4d")
    trip_id: str = Field(..., description="Associated trip ID", example="TRIP001")
    event_type: Literal["weather_alert", "delay", "cancellation", "traffic_disruption"] = Field(
        ..., description="Type of disruption event", example="delay"
    )
    severity: Literal["low", "medium", "high", "critical"] = Field(
        ..., description="Severity level of the disruption", example="high"
    )
    description: str = Field(..., description="Detailed description of the disruption", example="Train delayed by 120 minutes due to heavy rainfall.")
    source: str = Field(..., description="Trip origin", example="Bengaluru")
    destination: str = Field(..., description="Trip destination", example="Goa")
    travel_mode: Literal["train", "bus", "flight"] = Field(..., description="Mode of transportation", example="train")
    departure_time: Optional[str] = Field(None, description="Scheduled departure time in ISO format", example="2026-09-20T08:00:00")
    budget: Optional[float] = Field(None, description="Total trip budget in INR", example=15000)
    preferences: Optional[str] = Field(None, description="User travel preferences", example="fastest route")
    delay_minutes: int = Field(0, description="Delay duration in minutes", example=120)
    weather_condition: Optional[str] = Field(None, description="Weather condition code if applicable", example="heavy_rain")
    timestamp: str = Field(..., description="Event creation timestamp in ISO format", example="2026-09-14T10:00:00")

    @field_validator("event_id", "trip_id", "source", "destination")
    @classmethod
    def validate_non_empty_string(cls, v: str) -> str:
        if not isinstance(v, str) or not v or not v.strip():
            raise ValueError("Field cannot be empty.")
        return v.strip()

    @field_validator("delay_minutes")
    @classmethod
    def validate_delay_minutes(cls, v: int) -> int:
        if v < 0:
            raise ValueError("delay_minutes cannot be negative.")
        return v

    @field_validator("budget")
    @classmethod
    def validate_budget(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and v < 0:
            raise ValueError("budget must be a non-negative number.")
        return v


    @field_validator("weather_condition", mode="before")
    @classmethod
    def validate_weather_condition(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        v_norm = v.strip().lower()
        if v_norm not in VALID_WEATHER_CONDITIONS:
            raise ValueError(
                f"Invalid weather_condition '{v}'. Must be one of: {', '.join(sorted(VALID_WEATHER_CONDITIONS))}"
            )
        return v_norm


class DisruptionSimulationRequest(BaseModel):
    """
    Pydantic model for initiating/simulating a travel disruption.
    """
    trip_id: str = Field(..., description="Trip ID to disrupt", example="TRIP001")
    source: str = Field(..., description="Origin location", example="Bengaluru")
    destination: str = Field(..., description="Destination location", example="Goa")
    travel_mode: Literal["train", "bus", "flight"] = Field(..., description="Mode of travel", example="train")
    departure_time: Optional[str] = Field(None, description="Scheduled departure time in ISO format", example="2026-09-20T08:00:00")
    budget: Optional[float] = Field(None, description="Total trip budget in INR", example=15000)
    preferences: Optional[str] = Field(None, description="User travel preferences", example="fastest route")
    disruption_type: Optional[Literal["delay", "cancellation", "weather_alert", "traffic_disruption"]] = Field(
        None, description="Specific disruption to simulate. If None, generated randomly.", example="delay"
    )
    delay_minutes: Optional[int] = Field(None, description="Custom delay in minutes", example=120)
    weather_condition: Optional[str] = Field(None, description="Custom weather condition", example="heavy_rain")

    @field_validator("trip_id", "source", "destination")
    @classmethod
    def validate_non_empty_string(cls, v: str) -> str:
        if not isinstance(v, str) or not v or not v.strip():
            raise ValueError("Field cannot be empty.")
        return v.strip()

    @field_validator("delay_minutes")
    @classmethod
    def validate_delay_minutes(cls, v: Optional[int]) -> Optional[int]:
        if v is not None and v < 0:
            raise ValueError("delay_minutes cannot be negative.")
        return v

    @field_validator("budget")
    @classmethod
    def validate_budget(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and v < 0:
            raise ValueError("budget must be a non-negative number.")
        return v

    @field_validator("weather_condition", mode="before")
    @classmethod
    def validate_weather_condition(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        v_norm = v.strip().lower()
        if v_norm not in VALID_WEATHER_CONDITIONS:
            raise ValueError(
                f"Invalid weather_condition '{v}'. Must be one of: {', '.join(sorted(VALID_WEATHER_CONDITIONS))}"
            )
        return v_norm


class DisruptionDetectionResult(BaseModel):
    """
    Pydantic model for structured disruption detection evaluation.
    """
    disruption_detected: bool = Field(..., description="True if severe disruption detected", example=True)
    reason: str = Field(..., description="Reason for detection verdict", example="Train delayed by 120 minutes.")
    severity: Literal["low", "medium", "high", "critical"] = Field(..., description="Assigned severity rating", example="high")

