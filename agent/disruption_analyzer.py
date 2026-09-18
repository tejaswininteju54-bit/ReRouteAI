from typing import List, Dict, Any, Tuple
from agent.models import DisruptionItemPayload, DisruptionAnalysis

SEVERITY_ORDER = {
    "critical": 4,
    "high": 3,
    "medium": 2,
    "low": 1
}

SEVERITY_BY_RANK = {
    4: "critical",
    3: "high",
    2: "medium",
    1: "low"
}


def evaluate_single_disruption(item: DisruptionItemPayload) -> str:
    """
    Evaluates the severity level of a single disruption item according to specified business rules.
    Rules:
    - cancellation -> critical
    - heavy_rain / thunderstorm / storm -> high
    - delay >= 120 minutes -> high
    - delay > 30 minutes -> medium
    - traffic_disruption / heavy traffic -> medium
    - otherwise -> low
    """
    event_type = item.event_type
    delay = item.delay_minutes or 0
    weather = (item.weather_condition or "").lower()

    if event_type == "cancellation":
        return "critical"

    if weather in ["heavy_rain", "thunderstorm", "storm"]:
        return "high"

    if event_type == "delay" and delay >= 120:
        return "high"

    if event_type == "delay" and delay > 30:
        return "medium"

    if event_type == "traffic_disruption":
        return "medium"

    # Default check based on item.severity if provided
    if item.severity in SEVERITY_ORDER:
        return item.severity

    return "low"


def analyze_disruptions(disruptions: List[DisruptionItemPayload]) -> DisruptionAnalysis:
    """
    Analyzes all disruption events in the list, computing combined severity,
    disruption count, and whether itinerary replanning is required.
    """
    if not disruptions:
        return DisruptionAnalysis(
            requires_replanning=False,
            disruption_count=0,
            highest_severity="low",
            disruptions=[],
            summary="No disruptions detected."
        )

    highest_rank = 1
    disruption_types = []
    descriptions = []

    for d in disruptions:
        dtype = d.event_type
        if dtype not in disruption_types:
            disruption_types.append(dtype)

        if d.description:
            descriptions.append(d.description)

        sev = evaluate_single_disruption(d)
        rank = SEVERITY_ORDER.get(sev, 1)
        if rank > highest_rank:
            highest_rank = rank

    highest_severity = SEVERITY_BY_RANK[highest_rank]
    requires_replanning = highest_rank >= 2  # medium, high, or critical requires replanning

    count = len(disruptions)
    types_str = ", ".join(disruption_types)
    summary = f"{count} disruption(s) detected ({types_str}) with overall highest severity '{highest_severity.upper()}'. Replanning is {'required' if requires_replanning else 'not required'}."

    return DisruptionAnalysis(
        requires_replanning=requires_replanning,
        disruption_count=count,
        highest_severity=highest_severity,
        disruptions=disruption_types,
        summary=summary
    )
