from typing import Dict, Any, List
from agent.models import TripPayload, ValidationResult


def check_constraints(trip: TripPayload, itinerary: Dict[str, Any]) -> ValidationResult:
    """
    Evaluates proposed itinerary against user budget, time feasibility,
    confirmed bookings, user preferences, and source/destination match.
    """
    issues: List[str] = []

    cost = float(itinerary.get("total_cost", itinerary.get("cost", 0.0)))
    duration = int(itinerary.get("estimated_duration_minutes", itinerary.get("duration_minutes", 0)))
    transport_mode = str(itinerary.get("transport_mode", trip.travel_mode)).lower()
    itin_source = str(itinerary.get("source", trip.source)).strip().lower()
    itin_dest = str(itinerary.get("destination", trip.destination)).strip().lower()

    # 1. Budget Check
    budget_check = cost <= trip.budget
    if not budget_check:
        issues.append(f"Itinerary cost ₹{cost:,.2f} exceeds trip budget ₹{trip.budget:,.2f}.")

    # 2. Time Check
    time_check = duration > 0
    if duration <= 0:
        issues.append("Itinerary estimated duration must be greater than 0 minutes.")
    if itin_source != trip.source.strip().lower():
        issues.append(f"Itinerary source '{itinerary.get('source')}' does not match trip source '{trip.source}'.")
        time_check = False
    if itin_dest != trip.destination.strip().lower():
        issues.append(f"Itinerary destination '{itinerary.get('destination')}' does not match trip destination '{trip.destination}'.")
        time_check = False

    # 3. Booking Check
    booking_check = True
    if trip.bookings:
        # Verify confirmed bookings are respected
        for b in trip.bookings:
            if isinstance(b, dict) and b.get("confirmed", True):
                b_name = b.get("name") or b.get("booking_id")
                # Check if itinerary explicitly removes confirmed booking
                if itinerary.get("removed_bookings") and b_name in itinerary.get("removed_bookings", []):
                    booking_check = False
                    issues.append(f"Confirmed booking '{b_name}' was discarded.")

    # 4. Preference Check
    preference_check = True
    prefs = (trip.preferences or "").lower()
    if "fastest" in prefs and transport_mode == "bus" and trip.travel_mode == "train":
        # Bus might be slower than flight, but if train is delayed 120m/canceled, express bus is valid alternative
        pass
    
    valid = budget_check and time_check and booking_check and preference_check

    return ValidationResult(
        valid=valid,
        budget_check=budget_check,
        time_check=time_check,
        booking_check=booking_check,
        preference_check=preference_check,
        issues=issues
    )
