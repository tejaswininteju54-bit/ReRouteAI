import json
from dotenv import load_dotenv
import os
load_dotenv()

api_key = os.getenv("OPENROUTER_API_KEY")

print("\nAPI key loaded:", api_key is not None)

# Read trip details
with open("data/trip.json", "r") as file:
    trip = json.load(file)

# Read disruption details
with open("data/disruption.json", "r") as file:
    disruption = json.load(file)

print("===== ReRouteAI =====")

print("\nTrip Details:")
print("Destination:", trip["destination"])
print("Budget: ₹", trip["budget"])
print("Preferences:", trip["preferences"])

print("\nDisruption:")
print(disruption["description"])

print("\nOriginal Itinerary:")
for activity in trip["activities"]:
    print(
        activity["name"],
        "|",
        activity["start"],
        "-",
        activity["end"]
    )

print("\n===== IMPACT ANALYSIS =====")

delay = disruption["delay_minutes"]

if delay >= 60:
    print("⚠️ Major delay detected!")

    print("\nChecking activities...")

    for activity in trip["activities"]:
        if activity["name"] == "Fort":
            print("❌ Fort may no longer be feasible")

        elif activity["booking"]:
            print("✅", activity["name"], "- Booking preserved")

        else:
            print("✅", activity["name"], "- Still possible")

        print("\n===== CONSTRAINT CHECK =====")

print("\nChecking important constraints...")

for activity in trip["activities"]:

    # Check booking
    if activity["booking"]:
        print("🔒", activity["name"], "- Booking must be preserved")

    # Check priority
    if activity["priority"] == "high":
        print("⭐", activity["name"], "- High priority activity")

    # Check preference
    if activity["name"] == "Fort":
        if "historical places" in trip["preferences"]:
            print("❤️", activity["name"], "- Matches user preference")

    if activity["name"] == "Dinner":
        if "food" in trip["preferences"]:
            print("❤️", activity["name"], "- Matches user preference")  
print("\n===== REPLANNING =====")

new_itinerary = []

for activity in trip["activities"]:

    if activity["name"] == "Fort":
        print("❌ Removing Fort due to delay")

    else:
        new_itinerary.append(activity)
        print("✅ Keeping:", activity["name"])

print("\n===== NEW ITINERARY =====")

for activity in new_itinerary:
    print(
        activity["name"],
        "|",
        activity["start"],
        "-",
        activity["end"]
    )
print("\n===== SMART REPLANNING =====")

new_itinerary = []

delay = disruption["delay_minutes"]

for activity in trip["activities"]:

    if delay >= 60 and activity["priority"] == "high":
        if activity["booking"]:
            print("🔒 Keeping booked activity:", activity["name"])
            new_itinerary.append(activity)
        else:
            print("⚠️ High-priority activity affected:", activity["name"])
            print("➡️ Activity needs rescheduling")

    else:
        new_itinerary.append(activity)
        print("✅ Keeping:", activity["name"])

print("\n===== UPDATED ITINERARY =====")

for activity in new_itinerary:
    print(
        activity["name"],
        "|",
        activity["start"],
        "-",
        activity["end"]
    )
print("\n===== AI REASONING =====")

def ai_reasoning(trip, disruption):

    delay = disruption["delay_minutes"]

    print("AI is analyzing the disruption...")
    print("Delay:", delay, "minutes")

    if delay >= 60:
        decision = {
            "action": "reschedule",
            "activity": "Fort",
            "reason": "The 90-minute delay makes the original Fort visit difficult to complete on time."
        }

    else:
        decision = {
            "action": "keep",
            "activity": "Fort",
            "reason": "The delay is small enough to keep the original activity."
        }

    return decision


decision = ai_reasoning(trip, disruption)

print("\nAI Decision:")
print("Action:", decision["action"])
print("Activity:", decision["activity"])
print("Reason:", decision["reason"])
print("\n===== ALTERNATIVE PLAN =====")

if decision["action"] == "reschedule":

    alternative = {
        "activity": "Fort",
        "new_time": "10:00 - 12:00",
        "reason": "Move the Fort visit to an earlier available time to avoid the train delay."
    }

    print("Activity:", alternative["activity"])
    print("New Time:", alternative["new_time"])
    print("Reason:", alternative["reason"])

else:
    print("No changes required.")
print("\n===== PLAN VALIDATION =====")

new_start = 10
new_end = 12

print("Checking proposed time:", new_start, "-", new_end)

if new_start < 0 or new_end > 24:
    print("❌ Invalid time")
else:
    print("✅ Time format is valid")

# Check booking constraint
booking_conflict = False

for activity in trip["activities"]:
    if activity["booking"]:
        if activity["name"] == alternative["activity"]:
            booking_conflict = True

if booking_conflict:
    print("⚠️ Booking conflict detected")
else:
    print("✅ No booking conflict")

# Final validation
if new_start >= 0 and new_end <= 24 and not booking_conflict:
    print("✅ Alternative plan is VALID")
else:
    print("❌ Alternative plan needs modification")
print("\n===== REAL AI AGENT =====")

import requests
import json

def ask_ai_agent(trip, disruption):

    prompt = f"""
You are ReRouteAI, an autonomous travel replanning agent.

Trip:
Destination: {trip["destination"]}
Budget: ₹{trip["budget"]}
Preferences: {trip["preferences"]}
Activities: {trip["activities"]}

Disruption:
{disruption}

Analyze the disruption and create a better travel plan.

Rules:
1. Preserve confirmed bookings.
2. Respect the user's budget.
3. Respect user preferences.
4. Reschedule or remove activities affected by the disruption.
5. Avoid overlapping activities.
6. Give a reason for every major change.

Return ONLY valid JSON in exactly this format:

{{
    "changes": [
        {{
            "activity": "activity name",
            "action": "keep/reschedule/remove",
            "new_start": "HH:MM",
            "new_end": "HH:MM",
            "reason": "reason for the change"
        }}
    ],
    "summary": "short explanation of the new plan"
}}
"""

    response = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        },
        json={
            "model": "openai/gpt-4o-mini",
            "messages": [
                {
                    "role": "user",
                    "content": prompt
                }
            ]
        }
    )

    if response.status_code == 200:

        result = response.json()

        ai_text = result["choices"][0]["message"]["content"]

        try:
            ai_text = ai_text.replace("```json", "").replace("```", "").strip()

            ai_plan = json.loads(ai_text)

            return ai_plan

        except json.JSONDecodeError:
            print("❌ AI returned invalid JSON")
            print(ai_text)
            return None

    else:
        print("API Error:", response.status_code)
        print(response.text)
        return None


ai_plan = ask_ai_agent(trip, disruption)

print("\n===== STRUCTURED AI PLAN =====")

if ai_plan:
    print(json.dumps(ai_plan, indent=4))
print("\n===== PLAN VALIDATION =====")

def validate_ai_plan(ai_plan, trip):

    if not ai_plan:
        print("❌ No AI plan available")
        return False

    valid = True

    for change in ai_plan["changes"]:

        activity_name = change["activity"]
        action = change["action"]

        # Find the original activity
        original_activity = None

        for activity in trip["activities"]:
            if activity["name"] == activity_name:
                original_activity = activity
                break

        if original_activity is None:
            print("❌ Unknown activity:", activity_name)
            valid = False
            continue

        # Check confirmed booking
        if original_activity["booking"] and action == "remove":
            print("❌ Cannot remove confirmed booking:", activity_name)
            valid = False
        else:
            print("✅ Booking rule passed:", activity_name)

        # Check time for rescheduled activity
        if action == "reschedule":

            new_start = change.get("new_start")
            new_end = change.get("new_end")

            if not new_start or not new_end:
                print("❌ Missing new time:", activity_name)
                valid = False
                continue

            start_hour = int(new_start.split(":")[0])
            end_hour = int(new_end.split(":")[0])

            if start_hour >= end_hour:
                print("❌ Invalid time:", activity_name)
                valid = False
            else:
                print("✅ Time check passed:", activity_name)

    if valid:
        print("\n✅ FINAL PLAN: VALID")
    else:
        print("\n❌ FINAL PLAN: INVALID")

    return valid


is_valid = validate_ai_plan(ai_plan, trip)
   
