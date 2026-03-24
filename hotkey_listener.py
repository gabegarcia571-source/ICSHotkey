"""
hotkey_listener.py
Registers the global hotkey Ctrl+Shift+E and calls the pipeline trigger.

Dependencies:
    pip install keyboard pyperclip requests

Run this script in the background (e.g. via start-ics.bat) and it will
silently listen for the hotkey system-wide.

NOTE: On Windows, 'keyboard' requires the script to run as Administrator
      OR from a terminal with elevated privileges.
"""

import logging
import sys
import time

# ── Logging setup ─────────────────────────────────────────────────────────────
LOG_FILE = "ics_hotkey.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger(__name__)

HOTKEY = "ctrl+shift+e"


def main() -> None:
    try:
        import keyboard
    except ImportError:
        logger.error(
            "The 'keyboard' package is not installed.\n"
            "Run:  pip install keyboard"
        )
        sys.exit(1)

    from highlight_entrypoint import trigger

    logger.info("ICS Hotkey Listener started.")
    logger.info("Press  %s  to extract clipboard text into an ICS file.", HOTKEY.upper())
    logger.info("Press  Ctrl+C  in this window (or close it) to stop.")

    keyboard.add_hotkey(HOTKEY, trigger, suppress=False)

    try:
        keyboard.wait()            # Blocks forever; releases on Ctrl+C
    except KeyboardInterrupt:
        logger.info("Listener stopped by user.")


if __name__ == "__main__":
    main()
