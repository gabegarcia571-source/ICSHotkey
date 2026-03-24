"""
highlight_entrypoint.py
Called by the hotkey listener when Ctrl+Shift+E is pressed.

Flow:
  1. Read clipboard (with small delay)
  2. Validate text
  3. Show confirmation overlay (optional)
  4. Run calendar pipeline
  5. Silently add events to Outlook calendar via COM
  6. Show Windows toast notification
"""

import logging
import os
import subprocess
import threading
import time
from pathlib import Path

from clipboard_reader import read_clipboard
from ics_pipeline import run_calendar_pipeline

logger = logging.getLogger(__name__)

# ── Config ───────────────────────────────────────────────────────────────────
SKIP_CONFIRM   = False          # Set True to skip the Y/N overlay
OLLAMA_MODEL   = "llama3:latest"
OUTPUT_DIR     = None           # None → user's Downloads folder

# ── Debounce state ────────────────────────────────────────────────────────────
_DEBOUNCE_SECONDS  = 0.5
_last_trigger_time: float = 0.0
_trigger_lock      = threading.Lock()


def _add_to_outlook_silently(events: list[dict]) -> int:
    """
    Silently add events directly to Outlook calendar via COM.
    No dialogs, no prompts — events just appear in the calendar.

    Returns the number of events successfully added.
    """
    try:
        import win32com.client
    except ImportError:
        logger.error("pywin32 not installed. Run: pip install pywin32")
        return 0

    try:
        outlook  = win32com.client.Dispatch("Outlook.Application")
        calendar = outlook.GetNamespace("MAPI").GetDefaultFolder(9)  # 9 = olFolderCalendar
    except Exception as exc:
        logger.error("Could not connect to Outlook: %s", exc)
        return 0

    added = 0
    for ev in events:
        try:
            appt = calendar.Items.Add(1)  # 1 = olAppointmentItem

            appt.Subject  = ev.get("title", "Untitled Event")
            appt.Location = ev.get("location") or ""
            appt.Body     = ev.get("description") or ""

            date_str = ev.get("date", "")
            start_t  = ev.get("startTime")
            end_t    = ev.get("endTime")

            if start_t:
                appt.Start       = f"{date_str} {start_t}"
                appt.End         = f"{date_str} {end_t}" if end_t else f"{date_str} {start_t}"
                appt.AllDayEvent = False
            else:
                appt.Start       = f"{date_str} 00:00"
                appt.End         = f"{date_str} 00:00"
                appt.AllDayEvent = True

            cat = ev.get("category") or ""
            if cat:
                appt.Categories = cat

            appt.Save()
            added += 1
            logger.info("Added to Outlook: '%s' on %s", appt.Subject, date_str)

        except Exception as exc:
            logger.error("Failed to add event '%s': %s", ev.get("title"), exc)

    return added


def _notify(title: str, message: str) -> None:
    """
    Show a Windows balloon notification via PowerShell.
    No extra dependencies — works reliably on all Windows 10/11 machines.
    Runs in a background thread so it never blocks the pipeline.
    """
    def _send():
        try:
            safe_title   = title.encode("ascii", "ignore").decode()
            safe_message = message.encode("ascii", "ignore").decode()

            script = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "Add-Type -AssemblyName System.Drawing; "
                "$n = New-Object System.Windows.Forms.NotifyIcon; "
                "$n.Icon = [System.Drawing.SystemIcons]::Information; "
                "$n.Visible = $true; "
                f"$n.ShowBalloonTip(5000, '{safe_title}', '{safe_message}', "
                "[System.Windows.Forms.ToolTipIcon]::Info); "
                "Start-Sleep -Seconds 6; "
                "$n.Dispose()"
            )
            subprocess.Popen(
                ["powershell", "-WindowStyle", "Hidden", "-NonInteractive", "-Command", script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as exc:
            logger.debug("Toast notification failed (non-critical): %s", exc)

    threading.Thread(target=_send, daemon=True).start()


def run_hotkey_action() -> None:
    """
    Full hotkey action executed on Ctrl+Shift+E.
    Designed to run in a background thread so the hotkey listener stays responsive.
    """
    logger.info("Hotkey triggered — reading clipboard...")

    # 1. Read clipboard
    text = read_clipboard(delay_seconds=0.15)
    if not text:
        logger.warning("Clipboard empty or non-text — aborting.")
        _notify("ICS Hotkey", "Clipboard is empty. Nothing to extract.")
        return

    # 2. Optional confirmation overlay
    if not SKIP_CONFIRM:
        try:
            from confirm_overlay import ask_confirm
            confirmed = ask_confirm(text)
        except Exception as exc:
            logger.error("Confirmation overlay failed (%s) — proceeding without it.", exc)
            confirmed = True

        if not confirmed:
            logger.info("User cancelled at confirmation dialog.")
            return

    # 3. Run pipeline
    logger.info("Running calendar pipeline...")
    _notify("ICS Hotkey", "Extracting events, please wait...")

    try:
        events, ics_path = run_calendar_pipeline(
            text_input=text,
            model=OLLAMA_MODEL,
            output_dir=OUTPUT_DIR,
        )
    except Exception as exc:
        logger.error("Pipeline error: %s", exc)
        _notify("ICS Hotkey - Error", str(exc))
        return

    # 4. Silently add to Outlook, then notify
    count = len(events)
    logger.info("Pipeline complete. %d event(s). Adding to Outlook silently...", count)

    added = _add_to_outlook_silently(events)

    if added > 0:
        _notify(
            "ICS Hotkey - Done",
            f"{added} event{'s' if added != 1 else ''} added to your Outlook calendar",
        )
        logger.info("Done. %d event(s) added to calendar.", added)
    else:
        _notify("ICS Hotkey - Error", "Events extracted but could not add to Outlook.")
        logger.error("No events were added to Outlook.")


def trigger() -> None:
    """
    Public function called by hotkey_listener.py.
    Debounced to prevent the keyboard library from double-firing,
    then runs the action in a daemon thread.
    """
    global _last_trigger_time

    with _trigger_lock:
        now = time.monotonic()
        if now - _last_trigger_time < _DEBOUNCE_SECONDS:
            logger.debug(
                "Hotkey debounced (%.3fs since last trigger — ignoring duplicate).",
                now - _last_trigger_time,
            )
            return
        _last_trigger_time = now

    t = threading.Thread(target=run_hotkey_action, daemon=True)
    t.start()
