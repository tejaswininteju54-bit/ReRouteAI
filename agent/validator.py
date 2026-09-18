from typing import Dict, Any
from agent.models import TripPayload, ValidationResult
from agent.constraint_checker import check_constraints


def validate_replanned_itinerary(trip: TripPayload, itinerary: Dict[str, Any]) -> ValidationResult:
    """
    Validates a generated original or updated itinerary against budget limits,
    booking preservation, timing feasibility, and user preferences.
    """
    return check_constraints(trip, itinerary)
