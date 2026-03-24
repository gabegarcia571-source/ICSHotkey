@echo off
REM ─────────────────────────────────────────────────────────────────────────────
REM  start-ics.bat
REM  Starts Ollama and launches the global hotkey listener (Ctrl+Shift+E)
REM ─────────────────────────────────────────────────────────────────────────────

setx OLLAMA_ORIGINS "*" >nul 2>&1

REM 1. Start Ollama server
start "" "C:\Users\12022\AppData\Local\Programs\Ollama\ollama.exe" serve
timeout /t 3 >nul

REM 2. Launch the Python hotkey listener in a minimised window
set ICS_DIR=C:\Users\12022\Downloads\Full Organization\By_Project\Personal_Projects\ICS_Automator

start "ICS Hotkey Listener" /MIN cmd /k "cd /d "%ICS_DIR%" && python hotkey_listener.py"

echo.
echo  ✅ All components started.
echo     - Ollama server running
echo     - Hotkey listener: Ctrl+Shift+E  (see minimised window for logs)
echo.
timeout /t 4 >nul
