# Orato

Orato is a local/offline Windows voice dictation app (Wispr Flow-style workflow).

## What it does
- **ON/OFF toggle** (remembers state)
- **Double-tap Caps Lock** to start/stop dictation (global hotkey)
- Transcribes locally with **whisper.cpp** (no cloud/API keys)
- **Pastes text at the current cursor** in the active app (Ctrl+V)
- **History** (local), copy/paste last, export/clear
- **Text cleanup**: filler-word removal, basic self-correction, spacing cleanup
- **Voice commands**: comma, period, new line, new paragraph, question mark, etc.
- **Personal dictionary + snippets** (via Settings / config.json)
- **Tray app** with Start with Windows option
- Retro UI with a pixel toggle (Uiverse-inspired, adapted to Tkinter)
- Custom notification sound (`sound.wav`)

## Requirements (for building)
- Windows
- Python 3.10+ (tested on Python 3.15)
- PyInstaller (pip install pyinstaller)
- whisper.cpp Windows binaries (whisper-cli.exe + DLLs) in in/
- A Whisper model (e.g. ggml-base.en.bin) in models/

## Run from source
`powershell
python app.py
`

## Build
`powershell
python -m PyInstaller --noconsole --onefile --name Orato --icon icon.ico --clean app.py
`

## Notes
- in/ and models/ are intentionally gitignored because they are large/binary.
- The app stores local config/history/log next to the executable when installed.
- Double-tap Caps Lock is the default hotkey mode.

## Credits
- Pixel toggle UI adapted from Uiverse.io by santhosh_2608 (MIT): https://uiverse.io/santhosh_2608/foolish-elephant-3
