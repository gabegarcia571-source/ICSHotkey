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
import os
import socket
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
SINGLE_INSTANCE_PORT = 47631
_instance_socket: socket.socket | None = None


def _acquire_single_instance_lock() -> bool:
    """
    Acquire a localhost TCP port lock.
    If binding fails, another listener instance is already running.
    """
    global _instance_socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("127.0.0.1", SINGLE_INSTANCE_PORT))
        sock.listen(1)
    except OSError:
        sock.close()
        return False

    _instance_socket = sock
    return True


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
    import ics_pipeline

    if not _acquire_single_instance_lock():
        logger.error(
            "Another ICS hotkey listener appears to already be running. "
            "Close duplicate listener windows and try again."
        )
        sys.exit(1)

    logger.info("ICS Hotkey Listener started.")
    logger.info("Listener PID: %s", os.getpid())
    logger.info("Loaded pipeline module: %s", getattr(ics_pipeline, "__file__", "UNKNOWN"))
    logger.info("Loaded pipeline version: %s", getattr(ics_pipeline, "PIPELINE_VERSION", "NO_VERSION_ATTR"))
    logger.info("Press  %s  to extract clipboard text into an ICS file.", HOTKEY.upper())
    logger.info("Press  Ctrl+C  in this window (or close it) to stop.")

    keyboard.add_hotkey(HOTKEY, trigger, suppress=False)

    try:
        keyboard.wait()            # Blocks forever; releases on Ctrl+C
    except KeyboardInterrupt:
        logger.info("Listener stopped by user.")
    finally:
        if _instance_socket is not None:
            _instance_socket.close()


if __name__ == "__main__":
    main()
