from pydantic import BaseModel, Field, field_validator
from typing import List, Dict, Any, Optional, Literal


class BookingItem(BaseModel):
    booking_id: Optional[str] = Field(None, description="Booking identifier")
    type: Optional[str] = Field(None, description="Booking type (hotel, transport, activity, ticket)")
    name: Optional[str] = Field(None, description="Name of booked item or provider")
    confirmed: bool = Field(True, description="Whether booking is confirmed")
    cost: Optional[float] = Field(0.0, description="Cost of booking")


class TripPayload(BaseModel):
    trip_id: str = Field(..., description="Unique trip identifier", json_schema_extra={"example": "TRIP001"})
    source: str = Field(..., description="Origin location", json_schema_extra={"example": "Bengaluru"})
    destination: str = Field(..., description="Destination location", json_schema_extra={"example": "Goa"})
    travel_mode: Literal["train", "bus", "flight"] = Field(..., description="Primary travel mode", json_schema_extra={"example": "train"})
    departure_time: str = Field(..., description="ISO departure timestamp", json_schema_extra={"example": "2026-09-20T08:00:00"})
    budget: float = Field(..., description="Total trip budget in INR", json_schema_extra={"example": 15000.0})
    preferences: Optional[str] = Field("", description="User preferences", json_schema_extra={"example": "fastest route"})
    bookings: Optional[List[Dict[str, Any]]] = Field(default_factory=list, description="Existing user bookings")

    @field_validator("trip_id", "source", "destination")
    @classmethod
    def validate_non_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Field cannot be empty.")
        return v.strip()

    @field_validator("budget")
    @classmethod
    def validate_budget(cls, v: float) -> float:
        if v < 0:
            raise ValueError("Budget cannot be negative.")
        return v


class DisruptionItemPayload(BaseModel):
    event_id: Optional[str] = Field(None, description="Unique event ID", json_schema_extra={"example": "EVT-1234"})
    event_type: Literal["weather_alert", "delay", "cancellation", "traffic_disruption"] = Field(..., description="Type of disruption")
    severity: Optional[Literal["low", "medium", "high", "critical"]] = Field(None, description="Assigned severity level")
    description: str = Field(..., description="Human-readable disruption description")
    delay_minutes: int = Field(0, description="Delay duration in minutes")
    weather_condition: Optional[str] = Field(None, description="Weather condition code")
    timestamp: Optional[str] = Field(None, description="Event creation timestamp")


class ReplanPayload(BaseModel):
    trip: TripPayload = Field(..., description="Trip metadata and user parameters")
    disruptions: List[DisruptionItemPayload] = Field(..., description="List of disruption events affecting the trip")

    @field_validator("disruptions")
    @classmethod
    def validate_disruptions_not_empty(cls, v: List[DisruptionItemPayload]) -> List[DisruptionItemPayload]:
        if not v:
            raise ValueError("Disruptions list cannot be empty for replanning.")
        return v


class DisruptionAnalysis(BaseModel):
    requires_replanning: bool = Field(..., description="True if replanning is necessary")
    disruption_count: int = Field(..., description="Total number of disruptions evaluated")
    highest_severity: Literal["critical", "high", "medium", "low"] = Field(..., description="Highest computed severity")
    disruptions: List[str] = Field(..., description="List of disruption types encountered")
    summary: str = Field(..., description="Concise summary of combined disruption impact")


class ValidationResult(BaseModel):
    valid: bool = Field(..., description="Overall validity status")
    budget_check: bool = Field(..., description="Passed budget constraints")
    time_check: bool = Field(..., description="Passed schedule timing constraints")
    booking_check: bool = Field(..., description="Passed booking preservation constraints")
    preference_check: bool = Field(..., description="Passed user preference constraints")
    issues: List[str] = Field(default_factory=list, description="List of constraint violations if any")


class ReplanResponse(BaseModel):
    status: str = Field("success", description="Status code or status message")
    trip_id: str = Field(..., description="Trip identifier")
    analysis: DisruptionAnalysis = Field(..., description="Structured disruption analysis")
    original_itinerary: Dict[str, Any] = Field(..., description="Original itinerary representation")
    updated_itinerary: Dict[str, Any] = Field(..., description="Generated updated itinerary")
    validation: ValidationResult = Field(..., description="Itinerary validation results")
