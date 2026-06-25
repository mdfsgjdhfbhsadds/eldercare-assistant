from mcp.server.fastmcp import FastMCP
import sys

# Initialize the server
mcp = FastMCP("eldercare-mcp")

# In-memory mock database
medications = [
    {
        "name": "Lisinopril",
        "dosage": "10mg",
        "frequency": "Once daily in the morning",
        "taken_logs": ["2026-06-23 08:00:00"]
    },
    {
        "name": "Metformin",
        "dosage": "500mg",
        "frequency": "Twice daily with meals",
        "taken_logs": ["2026-06-22 19:30:00", "2026-06-23 08:30:00"]
    }
]

doctor_availability = [
    {
        "doctor": "Dr. Smith (Cardiologist)",
        "slots": ["Friday at 10:00 AM", "Friday at 2:00 PM"]
    },
    {
        "doctor": "Dr. Davis (General Practitioner)",
        "slots": ["Monday at 9:00 AM", "Monday at 11:30 AM"]
    }
]

appointments = []

@mcp.tool()
def get_medication_schedule() -> str:
    """Get the list of medications, their dosages, frequencies, and recent logs of when they were taken.
    
    Returns:
        A text description of the medication schedule and intake logs.
    """
    print("Executing get_medication_schedule", file=sys.stderr)
    result = "Current Medication List & Schedule:\n"
    for med in medications:
        result += f"- {med['name']}: {med['dosage']} ({med['frequency']})\n"
        result += f"  Recent intake times: {', '.join(med['taken_logs']) if med['taken_logs'] else 'None'}\n"
    return result

@mcp.tool()
def record_medication_taken(name: str, timestamp: str) -> str:
    """Record that a medication was taken at a specific date/time.
    
    Args:
        name: The name of the medication (e.g. 'Lisinopril').
        timestamp: The date and time when it was taken (e.g. '2026-06-23 15:00:00').
        
    Returns:
        A confirmation message.
    """
    print(f"Executing record_medication_taken: {name} at {timestamp}", file=sys.stderr)
    for med in medications:
        if name.lower() in med["name"].lower():
            med["taken_logs"].append(timestamp)
            return f"Success: Recorded that {med['name']} was taken at {timestamp}."
    return f"Error: Medication '{name}' not found in active list."

@mcp.tool()
def get_doctor_availability() -> str:
    """Get available appointment slots for specialist and general practice doctors.
    
    Returns:
        A list of doctors and their open slots.
    """
    print("Executing get_doctor_availability", file=sys.stderr)
    result = "Doctor Availability:\n"
    for doc in doctor_availability:
        slots_str = ", ".join(doc["slots"]) if doc["slots"] else "No slots available"
        result += f"- {doc['doctor']}: {slots_str}\n"
    return result

@mcp.tool()
def schedule_doctor_visit(doctor: str, slot: str) -> str:
    """Book a specific appointment slot with a doctor.
    
    Args:
        doctor: The doctor's name or specialty (e.g. 'Dr. Smith').
        slot: The specific day/time slot (e.g. 'Friday at 2:00 PM').
        
    Returns:
        A confirmation message.
    """
    print(f"Executing schedule_doctor_visit: {doctor} for {slot}", file=sys.stderr)
    doc_found = False
    for doc in doctor_availability:
        if doctor.lower() in doc["doctor"].lower():
            doc_found = True
            matching_slots = [s for s in doc["slots"] if slot.lower() in s.lower()]
            if not matching_slots:
                return f"Error: Slot '{slot}' is not available for {doc['doctor']}. Available slots: {', '.join(doc['slots'])}"
            actual_slot = matching_slots[0]
            doc["slots"].remove(actual_slot)
            appointments.append({"doctor": doc["doctor"], "slot": actual_slot})
            return f"Success: Appointment booked with {doc['doctor']} for {actual_slot}."
            
    if not doc_found:
        return f"Error: Doctor '{doctor}' not found."
    return "Error scheduling visit."

if __name__ == "__main__":
    mcp.run()
