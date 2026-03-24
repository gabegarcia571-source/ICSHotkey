"""
clipboard_reader.py
Reads clipboard text with an optional delay to avoid race conditions
when triggered immediately after a keyboard shortcut.
"""

import time
import logging

logger = logging.getLogger(__name__)

def read_clipboard(delay_seconds: float = 0.15) -> str | None:
    """
    Read current clipboard text content.

    Args:
        delay_seconds: Small pause before reading to let the OS finish
                       copying after Ctrl+C / highlight+copy.

    Returns:
        Clipboard text string, or None if clipboard is empty / not text.
    """
    try:
        import pyperclip
    except ImportError:
        logger.error("pyperclip not installed. Run: pip install pyperclip")
        return None

    if delay_seconds > 0:
        time.sleep(delay_seconds)

    try:
        text = pyperclip.paste()
    except Exception as exc:
        logger.error("Failed to read clipboard: %s", exc)
        return None

    if not isinstance(text, str) or not text.strip():
        logger.info("Clipboard is empty or non-text.")
        return None

    logger.info("Clipboard read: %d characters", len(text))
    return text.strip()
