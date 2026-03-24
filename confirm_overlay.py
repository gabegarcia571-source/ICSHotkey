"""
confirm_overlay.py
Lightweight confirmation overlay shown after clipboard capture.
Displays detected text preview and asks "Create ICS? (Y/N)".

This is OPTIONAL — set SKIP_CONFIRM = True in highlight_entrypoint.py
to bypass entirely.
"""

import tkinter as tk
from tkinter import font as tkfont


def ask_confirm(preview_text: str, max_preview_chars: int = 200) -> bool:
    """
    Show a small always-on-top confirmation dialog.

    Args:
        preview_text:      The clipboard text (truncated for display).
        max_preview_chars: How many chars to show in the preview.

    Returns:
        True if user confirmed (Y / Enter), False if cancelled (N / Escape / X).
    """
    truncated = preview_text[:max_preview_chars]
    if len(preview_text) > max_preview_chars:
        truncated += "…"

    result = {"confirmed": False}

    root = tk.Tk()
    root.title("ICS Hotkey — Confirm")
    root.resizable(False, False)
    root.attributes("-topmost", True)          # always on top
    root.attributes("-alpha", 0.97)

    # ── Styling ──────────────────────────────────────────────────────────────
    BG       = "#1e1e2e"
    FG       = "#cdd6f4"
    ACCENT   = "#89b4fa"
    BTN_YES  = "#a6e3a1"
    BTN_NO   = "#f38ba8"
    BTN_FG   = "#1e1e2e"

    root.configure(bg=BG)
    root.geometry("420x220")

    # Centre on screen
    root.update_idletasks()
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    x  = (sw - 420) // 2
    y  = (sh - 220) // 2
    root.geometry(f"420x220+{x}+{y}")

    # ── Header ────────────────────────────────────────────────────────────────
    hdr = tk.Label(
        root, text="📅  Event detected — create ICS?",
        bg=BG, fg=ACCENT, font=("Segoe UI", 12, "bold"), anchor="w",
        padx=14, pady=10,
    )
    hdr.pack(fill="x")

    # ── Preview box ───────────────────────────────────────────────────────────
    preview = tk.Text(
        root, height=5, wrap="word",
        bg="#313244", fg=FG, relief="flat",
        font=("Segoe UI", 10), padx=10, pady=6,
        bd=0, highlightthickness=0,
    )
    preview.insert("1.0", truncated)
    preview.configure(state="disabled")
    preview.pack(fill="x", padx=12)

    # ── Buttons ───────────────────────────────────────────────────────────────
    btn_frame = tk.Frame(root, bg=BG)
    btn_frame.pack(pady=12)

    def on_yes(event=None):
        result["confirmed"] = True
        root.destroy()

    def on_no(event=None):
        result["confirmed"] = False
        root.destroy()

    yes_btn = tk.Button(
        btn_frame, text="✅  Yes, create ICS  (Enter)",
        bg=BTN_YES, fg=BTN_FG, font=("Segoe UI", 10, "bold"),
        relief="flat", padx=14, pady=6, cursor="hand2",
        command=on_yes,
    )
    yes_btn.pack(side="left", padx=6)

    no_btn = tk.Button(
        btn_frame, text="✖  Cancel  (Esc)",
        bg=BTN_NO, fg=BTN_FG, font=("Segoe UI", 10, "bold"),
        relief="flat", padx=14, pady=6, cursor="hand2",
        command=on_no,
    )
    no_btn.pack(side="left", padx=6)

    root.bind("<Return>",  on_yes)
    root.bind("<KP_Enter>", on_yes)
    root.bind("<Escape>",  on_no)
    root.bind("<y>",       on_yes)
    root.bind("<Y>",       on_yes)
    root.bind("<n>",       on_no)
    root.bind("<N>",       on_no)

    root.protocol("WM_DELETE_WINDOW", on_no)
    root.mainloop()

    return result["confirmed"]
