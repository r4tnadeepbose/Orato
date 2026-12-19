# Orato

**Local offline voice dictation for Windows** — double-tap Caps Lock to start/stop recording, transcribe locally with whisper.cpp, and paste at your cursor in any app. No cloud, no API keys, no subscriptions.

Retro/old-school UI with a pixel-toggle switch (adapted from Uiverse.io).

<p align="left">
  <img src="https://img.shields.io/badge/Windows-10%2F11-blue?style=for-the-badge&logo=windows" />
  <img src="https://img.shields.io/badge/Python-3.10+-yellow?style=for-the-badge&logo=python" />
  <img src="https://img.shields.io/badge/whisper.cpp-local-green?style=for-the-badge" />
  <img src="https://img.shields.io/badge/License-MIT-lightgrey?style=for-the-badge" />
</p>

---

## 🎯 What Orato does

| Feature | Description |
|---------|-------------|
| **Global hotkey** | Double-tap **Caps Lock** to start/stop dictation from any app — works in the background and while minimized |
| **Offline transcription** | Uses local `whisper.cpp` + `ggml-base.en.bin` model — no API keys, no cloud, no internet required |
| **Paste at cursor** | Transcribed text is copied and pasted (`Ctrl+V`) into the currently focused field/app |
| **ON/OFF toggle** | One-click toggle to enable/disable dictation; remembers your last state |
| **System tray** | Runs in the tray/taskbar with a right-click menu (Show, Toggle, Start with Windows, Quit) |
| **History** | Every transcription is saved locally; open the History window to search, copy, paste, delete, or export |
| **Text cleanup** | Removes filler words (um/uh/like…), handles self-corrections (“no actually…”), auto-capitalizes |
| **Voice commands** | Say “comma”, “period”, “new line”, “new paragraph”, “question mark”, etc. |
| **Personal dictionary** | Custom word/phrase replacements via `config.json` |
| **Snippets** | Speak a shortcut to expand it to full text |
| **Retro UI** | Dark old-school interface with neon green/pink pixel toggle |
| **Beep feedback** | Soft beep sounds on start/stop/done (toggleable in Settings) |

---

## 📥 Download & Install

### Option 1: Pre-built installer (recommended)

1. Download the latest `Orato-Setup.exe` from the **[Releases](https://github.com/r4tnadeepbose/Orato/releases)** page (or build it yourself — see below).
2. Run `Orato-Setup.exe`.
3. The installer will:
   - Install Orato to `%LOCALAPPDATA%\Orato`
   - Create a **Desktop shortcut**
   - Create a **Start Menu** entry
   - Register an uninstaller
   - Launch Orato automatically
4. Open **Orato** from your Desktop or Start Menu.

### Option 2: Run from source

```powershell
# Clone the repo
git clone https://github.com/r4tnadeepbose/Orato.git
cd Orato

# Install dependencies
pip install pyinstaller

# Run directly
python app.py
```

> **Note:** `bin/` (whisper.cpp binaries) and `models/` (`ggml-base.en.bin`) are **not** in this repository because they are large binary files. You must download them manually and place them in the project folder before running or building (see Requirements below).

---

## 🚀 How to use

1. **Open Orato** from the Desktop shortcut or Start Menu.
2. **Turn it ON** — click the pixel toggle in the window (or use the tray menu → “Turn ON dictation”).
3. **Place your cursor** where you want the text to appear (Notepad, VS Code, browser search bar, ChatGPT, Slack, terminal, etc.).
4. **Double-tap Caps Lock** — the window turns red and shows `● LISTENING...`.
5. **Speak clearly** into your microphone.
6. **Double-tap Caps Lock again** to stop — Orato transcribes locally, pastes the text at your cursor, and saves it to History.
7. **Open History** from the main window to review, copy, or export past transcriptions.

### Tray menu
Right-click the Orato tray icon to:
- Show / Hide the window
- Turn dictation ON / OFF
- Toggle Start with Windows
- Open config / app folder
- Quit Orato

---

## ⚙️ Configuration

Orato saves settings to `config.json` next to the executable (or in the project folder when running from source).

Open **Settings** from the main window or edit `config.json` directly:

```json
{
  "enabled": true,
  "language": "en",
  "double_tap_window_ms": 400,
  "paste_after_transcribe": true,
  "start_with_windows": false,
  "threads": 0,
  "dictionary": {},
  "snippets": {},
  "remove_fillers": true,
  "auto_capitalize": true,
  "auto_punctuation": false,
  "keep_history": true,
  "voice_commands": true,
  "always_on_top": false,
  "sound_enabled": true,
  "llm_cleanup_enabled": false,
  "llm_model": "deepseek-coder:latest",
  "input_device_name": "Default microphone",
  "force_preferred_input_device": false
}
```

### Key options
- `language` — Whisper language code (e.g. `en`, `hi`, `es`, `auto`)
- `double_tap_window_ms` — Max gap between two Caps Lock taps (default `400`)
- `paste_after_transcribe` — Automatically paste (`Ctrl+V`) after transcription
- `remove_fillers` — Strip common filler words
- `voice_commands` — Enable spoken punctuation commands
- `sound_enabled` — Beep feedback on start/stop/done
- `keep_history` — Save transcriptions to local history
- `force_preferred_input_device` — Always use the selected microphone (don't fall back)

---

## 🔧 Build from source

```powershell
# 1. Clone
git clone https://github.com/r4tnadeepbose/Orato.git
cd Orato

# 2. Install PyInstaller
pip install pyinstaller

# 3. Add whisper.cpp binaries
# Download whisper-bin-x64.zip from https://github.com/ggml-org/whisper.cpp/releases
# Extract Release/ contents into ./bin/

# 4. Add whisper model
# Download ggml-base.en.bin from https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en.bin
# Place it in ./models/

# 5. Build
python -m PyInstaller --noconsole --onefile --name Orato --icon icon.ico --clean app.py

# 6. Output: dist\Orato.exe
```

### Build the installer
```powershell
# Create payload folder with Orato.exe + bin/ + models/ + config.json + icon.ico + sound.wav
# Then build:
python -m PyInstaller --noconsole --onefile --name "Orato-Setup" --icon icon.ico --clean --add-data "payload;payload" installer.py
```

---

## 📁 Project structure

```
Orato/
├── app.py              # Main application source
├── installer.py        # Windows installer source
├── config.json         # Default configuration
├── icon.ico            # Application icon
├── sound.wav           # Notification sound
├── README.md           # This file
├── .gitignore          # Git ignore rules
├── bin/                # whisper.cpp binaries (gitignored - download manually)
├── models/             # Whisper model files (gitignored - download manually)
└── Orato-Setup.exe     # Built installer (gitignored)
```

---

## 🛠 Troubleshooting

| Issue | Fix |
|-------|-----|
| **“No wave device is installed”** | Your microphone isn't available to Windows. Go to **Settings → Sound → Input** and make sure your mic is enabled and set as default. |
| **`waveInOpen failed (2)`** | The saved microphone device ID changed (common after Bluetooth reconnect). Open **Settings** in Orato and re-select your microphone. |
| **Transcription returns “(static)”** | Your Bluetooth headset is sending noisy audio. Make sure it's in **Hands-Free/HFP** mode, not A2DP stereo. Re-pair the headset if needed. |
| **Text doesn't paste** | Click into the text field first so it has focus, then double-tap Caps Lock. Some apps may need manual `Ctrl+V`. |
| **Orato won't start** | Make sure `bin/whisper-cli.exe` and `models/ggml-base.en.bin` exist. Only one instance can run at a time. |

---

## 🏗 Architecture

- **Language:** Python 3 + Tkinter
- **Audio capture:** Windows MCI (`winmm.dll`) — 16 kHz / 16-bit / mono WAV
- **Transcription:** `whisper.cpp` CLI (`whisper-cli.exe`) + local `ggml-base.en.bin` model
- **Hotkey:** Global low-level keyboard hook (`WH_KEYBOARD_LL`) — detects double-tap Caps Lock, suppresses the toggle, replays single taps
- **Text injection:** Clipboard + `SendInput` (`Ctrl+V`)
- **Packaging:** PyInstaller one-file executable (no console window)
- **Installer:** Custom PyInstaller wrapper that installs to `%LOCALAPPDATA%`, creates shortcuts, and registers an uninstaller

---

## 📜 License

This project is licensed under the **MIT License**.

Pixel toggle UI adapted from [Uiverse.io by santhosh_2608](https://uiverse.io/santhosh_2608/foolish-elephant-3) — MIT License, Copyright (c) santhosh_2608 (Santhosh Reddy).

---

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/your-feature`)
3. Commit your changes (`git commit -m "Add: your feature"`)
4. Push to the branch (`git push origin feature/your-feature`)
5. Open a Pull Request

---

## 📬 Contact

**Ratnadeep Bose** — [@r4tnadeepbose](https://github.com/r4tnadeepbose)

Project Link: [https://github.com/r4tnadeepbose/Orato](https://github.com/r4tnadeepbose/Orato)

---

> Orato is designed for local, private voice dictation. It does not send audio or text to any external server. All transcription happens on your machine.