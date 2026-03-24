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
PIPELINE_VERSION = "refactor-2026-03-24-v2"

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

WEEKDAY_KEYS_BY_LENGTH = sorted(WEEKDAY_MAP.keys(), key=len, reverse=True)
MONTH_NAME_MAP = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

def _build_system_prompt(today: date, date_hint: Optional[date], hint_reason: str) -> str:
    hint_line = (
        f"Resolved date hint from Python preprocessing: {date_hint.isoformat()} ({hint_reason})."
        if date_hint
        else "Resolved date hint from Python preprocessing: NONE."
    )
    return (
        "You are a calendar event extractor. Extract ALL events from the user's text.\n"
        "Return ONLY a valid JSON array. No markdown, no explanation.\n"
        "Schema for each event: title, date, startTime, endTime, location, description.\n"
        "Date format must be YYYY-MM-DD. Time format must be HH:MM in 24-hour format or null.\n"
        f"Today is {today.strftime('%A, %B %d, %Y')}.\n"
        f"{hint_line}\n"
        "If a resolved date hint exists and this appears to be a single-event note, use that date exactly.\n"
        "Only override the hint when the text provides a clear explicit calendar date for that same event."
    )

# ── The Logic Firewalls ──────────────────────────────────────────────────────

def _normalize_text_for_date_parse(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _clean_source_text(text: str) -> str:
    """Normalize input text to reduce noise before sending it to the model."""
    cleaned = text.replace("\r", "\n")
    cleaned = re.sub(r"[\t\x0b\x0c]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _find_weekday_token(text: str) -> tuple[Optional[str], Optional[int]]:
    """Find the first weekday token with word boundaries, prioritizing longer aliases."""
    for key in WEEKDAY_KEYS_BY_LENGTH:
        pattern = rf"\b{re.escape(key)}\b"
        match = re.search(pattern, text)
        if match:
            return key, WEEKDAY_MAP[key]
    return None, None


def _next_weekday(today: date, weekday_idx: int, include_today: bool = False) -> date:
    days_ahead = (weekday_idx - today.weekday()) % 7
    if not include_today and days_ahead == 0:
        days_ahead = 7
    return today + timedelta(days=days_ahead)


def _safe_make_date(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _normalize_2_digit_year(y: int) -> int:
    if y < 100:
        return 2000 + y
    return y


def _coerce_ambiguous_year(month: int, day: int, today: date) -> Optional[date]:
    candidate = _safe_make_date(today.year, month, day)
    if not candidate:
        return None
    if candidate < (today - timedelta(days=MAX_PAST_DAYS)):
        return _safe_make_date(today.year + 1, month, day)
    return candidate


def _extract_explicit_date(text: str, today: date) -> tuple[Optional[date], str]:
    """Extract explicit date mentions before relative cue handling."""
    iso_match = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", text)
    if iso_match:
        y, m, d = map(int, iso_match.groups())
        parsed = _safe_make_date(y, m, d)
        if parsed:
            return parsed, "explicit-iso"

    numeric_match = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", text)
    if numeric_match:
        m = int(numeric_match.group(1))
        d = int(numeric_match.group(2))
        y_raw = numeric_match.group(3)
        if y_raw:
            y = _normalize_2_digit_year(int(y_raw))
            parsed = _safe_make_date(y, m, d)
        else:
            parsed = _coerce_ambiguous_year(m, d, today)
        if parsed:
            return parsed, "explicit-numeric"

    month_keys = "|".join(sorted(MONTH_NAME_MAP.keys(), key=len, reverse=True))
    month_pattern = rf"\b({month_keys})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s*(\d{{2,4}}))?\b"
    month_match = re.search(month_pattern, text)
    if month_match:
        month_name, day_str, year_str = month_match.groups()
        m = MONTH_NAME_MAP[month_name]
        d = int(day_str)
        if year_str:
            y = _normalize_2_digit_year(int(year_str))
            parsed = _safe_make_date(y, m, d)
        else:
            parsed = _coerce_ambiguous_year(m, d, today)
        if parsed:
            return parsed, f"explicit-month-name({month_name})"

    return None, "no-explicit-date"


def _extract_target_date_from_text(source_text: str, today: date) -> tuple[Optional[date], str, bool]:
    """
    Build a deterministic target date from relative cues in source text.
    Returns (target_date, reason).
    """
    text = _normalize_text_for_date_parse(source_text)

    explicit_date, explicit_reason = _extract_explicit_date(text, today)
    if explicit_date:
        return explicit_date, explicit_reason, True

    if re.search(r"\bday\s+after\s+tomorrow\b", text):
        return today + timedelta(days=2), "day-after-tomorrow", False

    has_tomorrow = bool(re.search(r"\btomorrow\b", text))
    has_today = bool(re.search(r"\b(today|tonight)\b", text))

    weekday_token, weekday_idx = _find_weekday_token(text)
    weekday_date = None
    if weekday_idx is not None:
        if re.search(rf"\bnext\s+{re.escape(weekday_token)}\b", text):
            weekday_date = _next_weekday(today, weekday_idx, include_today=False) + timedelta(days=7)
            weekday_reason = f"next-{weekday_token}"
        elif re.search(rf"\bthis\s+{re.escape(weekday_token)}\b", text):
            weekday_date = _next_weekday(today, weekday_idx, include_today=True)
            weekday_reason = f"this-{weekday_token}"
        else:
            weekday_date = _next_weekday(today, weekday_idx, include_today=False)
            weekday_reason = f"weekday-{weekday_token}"
    else:
        weekday_reason = ""

    if has_tomorrow and weekday_date is not None:
        tomorrow = today + timedelta(days=1)
        if tomorrow.weekday() == weekday_date.weekday():
            return tomorrow, "tomorrow+weekday-aligned", False
        return weekday_date, f"weekday-preferred({weekday_reason})", False

    if has_tomorrow:
        return today + timedelta(days=1), "tomorrow", False

    if weekday_date is not None:
        return weekday_date, weekday_reason, False

    if has_today:
        return today, "today", False

    return None, "no-relative-cue", False

def _validate_dates(events: list[dict], source_text: str, date_hint: Optional[date], hint_reason: str, hint_is_explicit: bool) -> list[dict]:
    """
    Applied AFTER the LLM runs to catch 'Today' bugs and 'Far Future' hallucinations.
    """
    today = date.today()
    future_cutoff = today + timedelta(days=MAX_FUTURE_DAYS)
    past_cutoff = today - timedelta(days=MAX_PAST_DAYS)
    single_event = len(events) == 1

    logger.info(
        "Date validation context: target=%s reason=%s single_event=%s",
        date_hint.isoformat() if date_hint else "None",
        hint_reason,
        single_event,
    )
    
    for ev in events:
        ev_date = None
        if ev.get("date"):
            try:
                ev_date = datetime.strptime(ev["date"], "%Y-%m-%d").date()
            except ValueError:
                ev_date = None

        if ev_date is None and date_hint:
            ev_date = date_hint
            logger.info("Applied date hint to missing/invalid date for '%s': %s", ev.get("title", "Untitled Event"), ev_date.isoformat())
        elif ev_date is None:
            continue

        original_date = ev_date

        # 1. Prefer deterministic Python hint in single-event or explicit-date scenarios.
        if date_hint and (single_event or hint_is_explicit):
            if ev_date != date_hint:
                logger.info(
                    "🔄 STRONG OVERRIDE: LLM date %s -> %s (reason=%s)",
                    ev_date.isoformat(),
                    date_hint.isoformat(),
                    hint_reason,
                )
                ev_date = date_hint

        # 2. Past-date correction via year bumping.
        while ev_date < past_cutoff:
            ev_date = ev_date.replace(year=ev_date.year + 1)

        # 3. Future-hallucination correction.
        if ev_date > future_cutoff:
            if date_hint:
                ev_date = date_hint
                logger.info(
                    "🔄 RE-ROUTE: LLM hallucinated %s. Corrected to %s (reason=%s).",
                    ev["date"],
                    ev_date.isoformat(),
                    hint_reason,
                )
            else:
                ev_date = today + timedelta(days=1)
                logger.warning(f"⚠️ CAP: LLM suggested {ev['date']}. Snapping to tomorrow.")

        if ev_date != original_date:
            logger.info(
                "Final date correction for '%s': %s -> %s",
                ev.get("title", "Untitled Event"),
                original_date.isoformat(),
                ev_date.isoformat(),
            )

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
    logger.info("Pipeline version: %s", PIPELINE_VERSION)
    cleaned_text = _clean_source_text(text_input)
    today = date.today()
    date_hint, hint_reason, hint_is_explicit = _extract_target_date_from_text(cleaned_text, today)

    logger.info("Pipeline source preview: %s", cleaned_text[:160])
    logger.info(
        "Preprocess date hint: %s (reason=%s explicit=%s)",
        date_hint.isoformat() if date_hint else "None",
        hint_reason,
        hint_is_explicit,
    )

    system_prompt = _build_system_prompt(today, date_hint, hint_reason)
    
    payload = {
        "model": model,
        "stream": False,
        "options": {
            "temperature": 0,
            "top_p": 1,
            "seed": 42,
        },
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": (
                    "Extract calendar events from this cleaned text. "
                    "If a Python date hint is present in system instructions, follow it unless a clear explicit date conflicts.\n\n"
                    f"Cleaned text: {cleaned_text}"
                ),
            },
        ]
    }
    
    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=60)
        resp.raise_for_status()
        raw_content = resp.json().get("message", {}).get("content", "")
        
        cleaned = re.sub(r"```json|```", "", raw_content, flags=re.IGNORECASE).strip()
        cleaned = _strip_trailing_commas(cleaned)
        events = json.loads(re.search(r"\[[\s\S]*\]", cleaned).group(0))
        logger.info("Raw model events: %s", json.dumps(events, ensure_ascii=False))
        
        # Apply the Python "Firewall" corrections
        events = _validate_dates(events, cleaned_text, date_hint, hint_reason, hint_is_explicit)

        # Final guard: for single-event notes with a resolved hint, enforce date right before save.
        if date_hint and len(events) == 1:
            prior = events[0].get("date")
            enforced = date_hint.isoformat()
            if prior != enforced:
                logger.info(
                    "🛡️ FINAL GUARD: forcing single-event date %s -> %s (reason=%s)",
                    prior,
                    enforced,
                    hint_reason,
                )
                events[0]["date"] = enforced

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