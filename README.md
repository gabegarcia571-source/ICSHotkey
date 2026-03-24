# ICS Hotkey Listener — Setup & Usage

## What this adds
A **global hotkey** (`Ctrl+Shift+E`) that:
1. Captures whatever text is in your clipboard
2. Shows a small confirmation dialog ("Create ICS?")
3. Sends the text through the same Ollama extraction pipeline used by the HTML tool
4. Saves a `.ics` file to your **Downloads** folder
5. Opens it automatically in Outlook

The existing HTML tool (`local_ics_CalendarImprovementProjectPersonal.html`) is **not modified**.

---

## Folder structure
Place everything inside your existing `ICS_Automator` folder:

```
ICS_Automator/
├── local_ics_CalendarImprovementProjectPersonal.html   ← unchanged
├── start-ics.bat                                        ← REPLACE with new version
└── ICS_Hotkey/
    ├── hotkey_listener.py
    ├── highlight_entrypoint.py
    ├── clipboard_reader.py
    ├── confirm_overlay.py
    ├── ics_pipeline.py
    └── requirements.txt
```

---

## One-time setup

```bat
cd ICS_Hotkey
pip install -r requirements.txt
```

> **Administrator note:** The `keyboard` library needs elevated privileges on Windows.  
> Right-click `start-ics.bat` → **Run as administrator** (recommended), OR run  
> `python hotkey_listener.py` from an elevated terminal.

---

## Daily use

1. Run `start-ics.bat` (replaces the old one — does everything the old one did, plus starts the listener)
2. Highlight any text anywhere (email, browser, Word, etc.)
3. Copy it (`Ctrl+C`)
4. Press `Ctrl+Shift+E`
5. Confirm in the dialog → Outlook opens with the event

---

## Config options (`highlight_entrypoint.py`)

| Variable | Default | Description |
|---|---|---|
| `SKIP_CONFIRM` | `False` | Set `True` to skip the Y/N dialog |
| `OLLAMA_MODEL` | `"llama3:latest"` | Switch to `"phi3:latest"` if preferred |
| `OUTPUT_DIR` | `None` (→ Downloads) | Override save location |

---

## Logs

`ics_hotkey.log` is written next to `hotkey_listener.py` and also printed to the listener window. Check it if extraction fails.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| "Cannot reach Ollama" | Make sure Ollama is running (start-ics.bat does this) |
| Hotkey not responding | Run as Administrator |
| "No events found" | The model couldn't parse the text — try llama3 over phi3 |
| Clipboard empty warning | Copy the text first (`Ctrl+C`), *then* press `Ctrl+Shift+E` |
