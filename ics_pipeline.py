import json
import logging
import re
import time
import uuid
import requests
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

# Setup clear logging for re-routing visibility
logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)

# ── Configuration ────────────────────────────────────────────────────────────
OLLAMA_URL      = "http://localhost:11434/api/chat"
DEFAULT_MODEL   = "llama3:latest"
MAX_PAST_DAYS   = 7
MAX_FUTURE_DAYS = 45 

WEEKDAY_MAP = {
    "monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2, "weds": 2, "thursday": 3, "thu": 3, "thurs": 3,
    "friday": 4, "fri": 4, "saturday": 5, "sat": 5, "sunday": 6, "sun": 6,
}

# ── System Prompt (Updated with Weekday Strategy) ────────────────────────────
SYSTEM_PROMPT = (
    "You are a calendar event extractor. Extract ALL events from the user's text.\n"
    "Return ONLY a valid JSON array. No markdown, no explanation.\n"
    "Today is " + date.today().strftime("%A, %B %d, %Y") + ".\n"
    "STRATEGY: If a weekday is mentioned (e.g., 'Wednesday'), calculate the date for the "
    "NEXT upcoming occurrence of that weekday. Do not just use today's date.\n"
    "Use 2026 for ambiguous dates unless that date has passed, then use 2027."
)

# ── The Logic Firewalls ──────────────────────────────────────────────────────

def _resolve_weekday(text: str) -> Optional[date]:
    """Calculates the date of the next mentioned weekday relative to today."""
    text = text.lower()
    today = date.today()
    for key, weekday_idx in WEEKDAY_MAP.items():
        if key in text:
            days_ahead = weekday_idx - today.weekday()
            if days_ahead <= 0: # If today is Wed and text says Wed, we assume next week
                days_ahead += 7
            return today + timedelta(days=days_ahead)
    return None

def _validate_dates(events: list[dict], source_text: str) -> list[dict]:
    """
    Applied AFTER the LLM runs to catch 'Today' bugs and 'Far Future' hallucinations.
    """
    today = date.today()
    weekday_in_text = _resolve_weekday(source_text)
    
    for ev in events:
        if not ev.get("date"): continue
        
        try:
            ev_date = datetime.strptime(ev["date"], "%Y-%m-%d").date()
        except ValueError:
            continue

        # 1. FIX: The "Today Bug" (LLM laziness)
        # If the LLM says 'Today' but a specific weekday was in the text, override it.
        if ev_date == today and weekday_in_text:
            if today.weekday() != weekday_in_text.weekday(): # It's not actually today
                logger.info(f"🔄 OVERRIDE: LLM picked 'Today', but text says '{source_text}'. Re-routing to {weekday_in_text}.")
                ev_date = weekday_in_text

        # 2. FIX: Past Dates (Year Bumping)
        past_cutoff = today - timedelta(days=MAX_PAST_DAYS)
        while ev_date < past_cutoff:
            ev_date = ev_date.replace(year=ev_date.year + 1)

        # 3. FIX: Future Hallucinations (> 45 days)
        future_cutoff = today + timedelta(days=MAX_FUTURE_DAYS)
        if ev_date > future_cutoff:
            if weekday_in_text:
                ev_date = weekday_in_text
                logger.info(f"🔄 RE-ROUTE: LLM hallucinated {ev['date']}. Corrected to {ev_date}.")
            else:
                ev_date = today + timedelta(days=1)
                logger.warning(f"⚠️ CAP: LLM suggested {ev['date']}. Snapping to tomorrow.")

        ev["date"] = ev_date.isoformat()
    return events

# ── ICS & Utility Functions ──────────────────────────────────────────────────

def _strip_trailing_commas(text: str) -> str:
    return re.sub(r",\s*([}\]])", r"\1", text)

def _to_ics_dt(date_str: str, time_str: Optional[str]) -> str:
    y, m, d = date_str.split("-")
    if not time_str: return f"{y}{m.zfill(2)}{d.zfill(2)}"
    h, mi = time_str.split(":")
    return f"{y}{m.zfill(2)}{d.zfill(2)}T{h.zfill(2)}{mi.zfill(2)}00"

def build_ics(events: list[dict]) -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//EmailToICS//EN", "CALSCALE:GREGORIAN"]
    for i, ev in enumerate(events):
        dt_start = _to_ics_dt(ev["date"], ev.get("startTime"))
        dt_end = _to_ics_dt(ev["date"], ev.get("endTime")) if ev.get("endTime") else dt_start
        uid = f"ev-{i}-{int(time.time())}-{uuid.uuid4().hex[:8]}@emailtoics"
        
        lines.append("BEGIN:VEVENT")
        lines.append(f"UID:{uid}")
        lines.append(f"SUMMARY:{ev['title']}")
        if not ev.get("startTime"):
            lines.append(f"DTSTART;VALUE=DATE:{dt_start}")
            lines.append(f"DTEND;VALUE=DATE:{dt_end}")
        else:
            lines.append(f"DTSTART:{dt_start}")
            lines.append(f"DTEND:{dt_end}")
        if ev.get("location"): lines.append(f"LOCATION:{ev['location']}")
        if ev.get("description"): lines.append(f"DESCRIPTION:{ev['description']}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines)

# ── Main Pipeline ────────────────────────────────────────────────────────────

def run_calendar_pipeline(text_input: str, model: str = DEFAULT_MODEL, output_dir: Optional[str] = None):
    logger.info(f"--- Pipeline Start: {datetime.now().strftime('%H:%M:%S')} ---")
    
    payload = {
        "model": model, "stream": False,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Text to extract: {text_input}"}
        ]
    }
    
    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=60)
        resp.raise_for_status()
        raw_content = resp.json().get("message", {}).get("content", "")
        
        cleaned = re.sub(r"```json|```", "", raw_content, flags=re.IGNORECASE).strip()
        cleaned = _strip_trailing_commas(cleaned)
        events = json.loads(re.search(r"\[[\s\S]*\]", cleaned).group(0))
        
        # Apply the Python "Firewall" corrections
        events = _validate_dates(events, text_input)

        # Save result
        save_dir = Path(output_dir) if output_dir else Path.home() / "Downloads"
        save_dir.mkdir(parents=True, exist_ok=True)
        ics_path = save_dir / f"events_{time.strftime('%Y%m%d_%H%M%S')}.ics"
        ics_path.write_text(build_ics(events), encoding="utf-8")
        
        print(f"\n✅ Processing Complete.")
        for e in events:
            print(f"   📅 {e['date']} | {e['startTime'] or 'All Day'} | {e['title']}")
        
        return events, ics_path

    except Exception as e:
        logger.error(f"❌ Pipeline failed: {e}")
        return [], None