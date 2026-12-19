"""
Orato - local offline voice dictation for Windows.

- ON/OFF toggle (remembers state)
- Double-tap Caps Lock to start/stop dictation (global hotkey, works in background)
- Local offline transcription via whisper.cpp (no cloud, no API keys)
- Pastes transcribed text at the current cursor in the active app (Ctrl+V)
- System tray app with Show / Toggle / Start with Windows / Quit
- Detailed history of all transcriptions (saved locally)
- Retro / old-school UI with Uiverse-inspired pixel toggle

Credits:
  Pixel toggle adapted from Uiverse.io by santhosh_2608
  https://uiverse.io/santhosh_2608/foolish-elephant-3
  MIT License, Copyright (c) santhosh_2608 (Santhosh Reddy)
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path

try:
    import winsound
except Exception:  # pragma: no cover
    winsound = None

# ---------------------------------------------------------------------------
# Paths / constants
# ---------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
else:
    APP_DIR = Path(__file__).resolve().parent

CONFIG_PATH = APP_DIR / "config.json"
LOG_PATH = APP_DIR / "app.log"
HISTORY_PATH = APP_DIR / "history.json"
TEMP_WAV = Path(tempfile.gettempdir()) / "orato_recording.wav"
BIN_DIR = APP_DIR / "bin"
MODELS_DIR = APP_DIR / "models"
APP_NAME = "Orato"
MUTEX_NAME = "Local\\OratoDictationApp"
INJECT_MARKER = 0x4F52544F  # 'ORTO'

DEFAULT_CONFIG = {
    "enabled": True,
    "model_path": "models\\ggml-base.en.bin",
    "whisper_cli_path": "bin\\whisper-cli.exe",
    "language": "en",
    "double_tap_window_ms": 400,
    "paste_after_transcribe": True,
    "start_with_windows": False,
    "threads": 0,
    "dictionary": {},
    "snippets": {},
    "remove_fillers": True,
    "auto_capitalize": True,
    "auto_punctuation": False,
    "keep_history": True,
    "voice_commands": True,
    "always_on_top": False,
    "copy_to_clipboard_always": True,
    "sound_enabled": True,
    "llm_cleanup_enabled": False,
    "llm_model": "deepseek-coder:latest",
    "llm_endpoint": "http://127.0.0.1:11434/api/generate",
    "llm_prompt": "Rewrite the dictated text below. Fix grammar, punctuation, capitalization, and remove filler words. Keep the original meaning. Return ONLY the corrected text. Do not ask questions. Do not add explanations.\n\nDICTATED TEXT:\n{text}\n\nCORRECTED TEXT:\n",
    "input_device_id": -1,
    "input_device_name": "Default microphone",
    "preferred_input_device_name": "",
    "force_preferred_input_device": False,
}

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_COMMAND = 0x0111
WM_APP = 0x8000
WM_TRAYICON = WM_APP + 1
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_LBUTTONDBLCLK = 0x0203
VK_CAPITAL = 0x14
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002

ID_TRAY_SHOW = 1001
ID_TRAY_TOGGLE_ENABLED = 1002
ID_TRAY_AUTOSTART = 1003
ID_TRAY_OPEN_CONFIG = 1004
ID_TRAY_OPEN_FOLDER = 1005
ID_TRAY_QUIT = 1099

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
winmm = ctypes.WinDLL("winmm")

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

ULONG_PTR = wintypes.WPARAM
LRESULT = wintypes.LPARAM

class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]

class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]

class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]

class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]

class INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]

class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", INPUTUNION)]

class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wintypes.HICON),
    ]

NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
NIF_INFO = 0x00000010
NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIIF_INFO = 0x00000001
NIIF_NOSOUND = 0x00000010
TPM_RIGHTBUTTON = 0x0002
TPM_NONOTIFY = 0x0080
TPM_RETURNCMD = 0x0100
MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
MF_CHECKED = 0x00000008
MF_UNCHECKED = 0x00000000
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040
IDI_APPLICATION = 32512

LowLevelKeyboardProc = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
WNDPROCTYPE = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, LowLevelKeyboardProc, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.SendInput.argtypes = [wintypes.UINT, ctypes.c_void_p, ctypes.c_int]
user32.SendInput.restype = wintypes.UINT

user32.SetWindowLongPtrW.restype = ctypes.c_void_p
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
user32.CallWindowProcW.restype = LRESULT
user32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def log(msg: str) -> None:
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    try:
        print(line, flush=True)
    except Exception:
        pass
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_config() -> dict:
    cfg = DEFAULT_CONFIG.copy()
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                cfg.update(data)
        except Exception as e:
            log(f"Config read error: {e}")
    save_config(cfg)
    return cfg


def save_config(cfg: dict) -> None:
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except Exception as e:
        log(f"Config save error: {e}")


def load_history() -> list[dict]:
    if HISTORY_PATH.exists():
        try:
            data = json.loads(HISTORY_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(data, list):
                return data[-200:]
        except Exception:
            pass
    return []


def save_history(items: list[dict]) -> None:
    try:
        HISTORY_PATH.write_text(json.dumps(items[-200:], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as e:
        log(f"History save error: {e}")


def autostart_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}" --background'
    py = Path(sys.executable)
    pythonw = py.with_name("pythonw.exe")
    exe = str(pythonw if pythonw.exists() else py)
    return f'"{exe}" "{Path(__file__).resolve()}" --background'


def set_autostart(enabled: bool) -> None:
    import winreg
    key_path = r"Software\\Microsoft\\Windows\\CurrentVersion\\Run"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, "Orato", 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(key, "Orato")
            except FileNotFoundError:
                pass


def is_autostart_enabled() -> bool:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\\Microsoft\\Windows\\CurrentVersion\\Run", 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, "Orato")
            return True
    except OSError:
        return False


def acquire_single_instance() -> bool:
    handle = kernel32.CreateMutexW(None, True, MUTEX_NAME)
    if not handle:
        return True
    return ctypes.get_last_error() != 183


def send_caps_lock_tap() -> None:
    extra = ULONG_PTR(INJECT_MARKER)
    inputs = (INPUT * 2)()
    for i, flags in enumerate((0, KEYEVENTF_KEYUP)):
        inputs[i].type = INPUT_KEYBOARD
        inputs[i].union.ki.wVk = VK_CAPITAL
        inputs[i].union.ki.wScan = 0x3A
        inputs[i].union.ki.dwFlags = flags
        inputs[i].union.ki.time = 0
        inputs[i].union.ki.dwExtraInfo = extra
    user32.SendInput(2, ctypes.byref(inputs), ctypes.sizeof(INPUT))


def send_ctrl_v() -> None:
    extra = ULONG_PTR(0)
    inputs = (INPUT * 4)()
    seq = [(0x11, 0), (0x56, 0), (0x56, KEYEVENTF_KEYUP), (0x11, KEYEVENTF_KEYUP)]
    for i, (vk, flags) in enumerate(seq):
        inputs[i].type = INPUT_KEYBOARD
        inputs[i].union.ki.wVk = vk
        inputs[i].union.ki.dwFlags = flags
        inputs[i].union.ki.time = 0
        inputs[i].union.ki.dwExtraInfo = extra
    user32.SendInput(4, ctypes.byref(inputs), ctypes.sizeof(INPUT))


def copy_to_clipboard(text: str) -> None:
    p = subprocess.run(["clip.exe"], input=text.encode("utf-16le"), check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if p.returncode != 0:
        subprocess.run(
            ["powershell", "-NoProfile", "-Sta", "-Command", "Set-Clipboard -Value ([Console]::In.ReadToEnd())"],
            input=text.encode("utf-8"), check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


# ---------------------------------------------------------------------------
# Audio recorder (MCI waveaudio alias - reliable on Windows)
# ---------------------------------------------------------------------------
class WAVEINCAPSW(ctypes.Structure):
    _fields_ = [
        ("wMid", wintypes.WORD),
        ("wPid", wintypes.WORD),
        ("vDriverVersion", wintypes.UINT),
        ("szPname", wintypes.WCHAR * 32),
        ("dwFormats", wintypes.DWORD),
        ("wChannels", wintypes.WORD),
        ("wReserved1", wintypes.WORD),
    ]


def list_input_devices() -> list[dict]:
    n = int(winmm.waveInGetNumDevs())
    devices = [{"id": -1, "name": "Default microphone"}]
    caps = WAVEINCAPSW()
    for i in range(n):
        try:
            res = winmm.waveInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(WAVEINCAPSW))
            if res == 0:
                name = caps.szPname.strip() or f"Microphone {i + 1}"
                devices.append({"id": i, "name": name})
        except Exception:
            devices.append({"id": i, "name": f"Microphone {i + 1}"})
    return devices


class MCIRecorder:
    def __init__(self) -> None:
        self.alias = "orato_rec"
        self._recording = False
        self._out_path: Path | None = None
        self._device_id = -1

    def set_device(self, device_id: int) -> None:
        self._device_id = int(device_id)

    def _mci(self, command: str) -> tuple[int, str]:
        buf = ctypes.create_unicode_buffer(512)
        err = winmm.mciSendStringW(command, buf, 511, 0)
        return err, buf.value

    def _check(self, command: str) -> None:
        err, _ = self._mci(command)
        if err != 0:
            ebuf = ctypes.create_unicode_buffer(512)
            winmm.mciGetErrorStringW(err, ebuf, 511)
            raise RuntimeError(f"MCI {err} ({ebuf.value}) for: {command}")

    def start(self, out_path: Path) -> None:
        self.force_close()
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass
        self._out_path = out_path
        self._check(f"open new Type waveaudio Alias {self.alias}")
        self._check(f"set {self.alias} bitspersample 16 samplespersec 16000 channels 1 bytespersec 32000 alignment 2")
        self._check(f"record {self.alias}")
        self._recording = True

    def stop(self) -> Path | None:
        out = self._out_path
        was_recording = self._recording or self._alias_open()
        if not was_recording:
            return None
        try:
            self._mci(f"stop {self.alias}")
            if out is not None:
                err, _ = self._mci(f'save {self.alias} "{out}"')
                if err != 0:
                    ebuf = ctypes.create_unicode_buffer(512)
                    winmm.mciGetErrorStringW(err, ebuf, 511)
                    raise RuntimeError(f"MCI save failed ({err}): {ebuf.value}")
        finally:
            self._mci(f"close {self.alias}")
            self._recording = False
        if out and out.exists() and out.stat().st_size > 44:
            return out
        return None

    def force_close(self) -> None:
        try:
            self._mci(f"stop {self.alias}")
        except Exception:
            pass
        try:
            self._mci(f"close {self.alias}")
        except Exception:
            pass
        self._recording = False

    def _alias_open(self) -> bool:
        err, _ = self._mci(f"status {self.alias} mode")
        return err == 0

    @property
    def is_recording(self) -> bool:
        return self._recording


# ---------------------------------------------------------------------------
# Whisper.cpp local transcriber
# ---------------------------------------------------------------------------
class WhisperLocalTranscriber:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg

    def _resolve_cli(self) -> Path:
        p = Path(self.cfg.get("whisper_cli_path") or (BIN_DIR / "whisper-cli.exe"))
        if not p.is_absolute():
            p = APP_DIR / p
        if p.exists():
            return p
        alt = p.with_name("main.exe")
        if alt.exists():
            return alt
        raise FileNotFoundError(f"whisper-cli.exe not found at {p}")

    def _resolve_model(self) -> Path:
        configured = (self.cfg.get("model_path") or "").strip()
        if configured:
            p = Path(configured)
            if not p.is_absolute():
                p = APP_DIR / p
            if p.exists():
                return p
            raise FileNotFoundError(f"Model not found: {p}")
        models = sorted(MODELS_DIR.glob("ggml-*.bin"))
        if models:
            return models[0]
        raise FileNotFoundError(f"No whisper model found in {MODELS_DIR}")

    def transcribe(self, wav_path: Path) -> str:
        cli = self._resolve_cli()
        model = self._resolve_model()
        out_base = wav_path.with_suffix("")
        cmd = [str(cli), "-m", str(model), "-f", str(wav_path.resolve()), "-otxt", "-of", str(out_base.resolve()), "-nt", "-np"]
        lang = (self.cfg.get("language") or "").strip()
        if lang:
            cmd.extend(["-l", lang])
        threads = int(self.cfg.get("threads") or 0)
        if threads > 0:
            cmd.extend(["-t", str(threads)])
        log(f"Running whisper: {cli.name} model={model.name}")
        startupinfo = None
        creationflags = 0
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, startupinfo=startupinfo, creationflags=creationflags, cwd=str(cli.parent))
        txt_path = Path(str(out_base) + ".txt")
        try:
            if proc.returncode != 0:
                err = (proc.stderr or proc.stdout or "").strip()
                raise RuntimeError(f"whisper-cli failed ({proc.returncode}): {err[-600:]}")
            if not txt_path.exists():
                return (proc.stdout or "").strip()
            return txt_path.read_text(encoding="utf-8", errors="ignore").strip()
        finally:
            try:
                if txt_path.exists():
                    txt_path.unlink()
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Hotkey controller (global low-level keyboard hook, double-tap Caps Lock)
# ---------------------------------------------------------------------------
class HotkeyController:
    def __init__(self, on_double_tap, window_ms: int = 400) -> None:
        self.on_double_tap = on_double_tap
        self.window_ms = window_ms
        self._hook = None
        self._hook_cb = None
        self._pending = False
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()
        self._suppressed_keyup = False

    def install(self) -> None:
        if self._hook:
            return
        self._hook_cb = LowLevelKeyboardProc(self._callback)
        self._hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_cb, None, 0)
        if not self._hook:
            self._hook_cb = None
            raise ctypes.WinError(ctypes.get_last_error())
        log("Keyboard hook installed (double-tap Caps Lock)")

    def uninstall(self) -> None:
        if self._hook:
            user32.UnhookWindowsHookEx(self._hook)
            self._hook = None
            self._hook_cb = None
            log("Keyboard hook removed")
        with self._lock:
            t = self._timer
            self._timer = None
            self._pending = False
        if t:
            try:
                t.cancel()
            except Exception:
                pass

    def _callback(self, nCode, wParam, lParam):
        try:
            if nCode == 0 and lParam:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if kb.vkCode == VK_CAPITAL:
                    is_ours = (int(kb.dwExtraInfo) == INJECT_MARKER)
                    is_down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                    is_up = wParam in (WM_KEYUP, WM_SYSKEYUP)
                    if is_ours:
                        return user32.CallNextHookEx(self._hook, nCode, wParam, lParam)
                    if is_down:
                        self._handle_caps_down()
                        return 1
                    if is_up:
                        if self._suppressed_keyup or self._pending:
                            self._suppressed_keyup = False
                            return 1
                        return 1
        except Exception as e:
            log(f"Hook error: {e}")
        return user32.CallNextHookEx(self._hook, nCode, wParam, lParam)

    def _handle_caps_down(self) -> None:
        with self._lock:
            if self._pending:
                self._pending = False
                self._suppressed_keyup = True
                t = self._timer
                self._timer = None
                if t:
                    t.cancel()
                log("Double-tap Caps Lock detected")
                threading.Thread(target=self._safe_fire, daemon=True).start()
            else:
                self._pending = True
                self._suppressed_keyup = True
                t = threading.Timer(self.window_ms / 1000.0, self._single_tap_timeout)
                t.daemon = True
                self._timer = t
                t.start()

    def _single_tap_timeout(self) -> None:
        with self._lock:
            if not self._pending:
                return
            self._pending = False
            self._timer = None
        log("Single Caps Lock tap -> replay")
        send_caps_lock_tap()

    def _safe_fire(self) -> None:
        try:
            self.on_double_tap()
        except Exception as e:
            log(f"Double-tap callback error: {e}")


# ---------------------------------------------------------------------------
# Text rules (filler removal, snippets, dictionary, voice commands, cleanup)
# ---------------------------------------------------------------------------
def apply_text_rules(text: str, cfg: dict) -> str:
    out = " ".join(text.split()).strip()
    if not out:
        return out

    # Snippet expansion (spoken shortcut -> full text)
    snippets = cfg.get("snippets") or {}
    if isinstance(snippets, dict):
        for src, dst in snippets.items():
            if isinstance(src, str) and isinstance(dst, str) and src.strip():
                try:
                    out = re.sub(r"\b" + re.escape(src.strip()) + r"\b", dst, out, flags=re.IGNORECASE)
                except Exception:
                    pass

    # Voice commands (simple local command mode)
    if cfg.get("voice_commands", True):
        commands = [
            (r"\bnew paragraph\b", "\n\n"),
            (r"\bnew line\b", "\n"),
            (r"\btab key\b|\btab\b", "\t"),
            (r"\bquestion mark\b", "?"),
            (r"\bexclamation mark\b|\bexclamation point\b", "!"),
            (r"\bcomma\b", ","),
            (r"\bperiod\b|\bfull stop\b", "."),
            (r"\bcolon\b", ":"),
            (r"\bsemicolon\b", ";"),
            (r"\bdash\b", " - "),
            (r"\bopen paren\b|\bopen parenthesis\b", "("),
            (r"\bclose paren\b|\bclose parenthesis\b", ")"),
        ]
        for pat, rep in commands:
            out = re.sub(pat, rep, out, flags=re.IGNORECASE)

    # Remove common filler words (basic Wispr-like cleanup)
    if cfg.get("remove_fillers", True):
        fillers = r"\b(um+|uh+|er+|ah+|hmm+|like,|you know,|i mean,|basically,|actually,)\b"
        out2 = re.sub(fillers, "", out, flags=re.IGNORECASE)
        out2 = re.sub(r"\s{2,}", " ", out2).strip()
        out2 = re.sub(r"\s+([,.!?;:])", r"\1", out2)
        if out2:
            out = out2

    # Simple self-correction: "X no actually Y" / "X no wait Y" -> Y
    out = re.sub(r"(.+?)\b(?:no actually|no wait|sorry|i meant)\b\s+(.+)", r"\2", out, flags=re.IGNORECASE).strip() or out

    # Dictionary replacements (names/jargon)
    replacements = cfg.get("dictionary") or {}
    if isinstance(replacements, dict):
        for src, dst in replacements.items():
            if not isinstance(src, str) or not isinstance(dst, str) or not src.strip():
                continue
            try:
                out = re.sub(r"\b" + re.escape(src) + r"\b", dst, out, flags=re.IGNORECASE)
            except Exception:
                out = out.replace(src, dst)

    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r" *\n *", "\n", out)
    out = out.strip()
    if cfg.get("auto_capitalize", True) and out:
        out = out[0].upper() + out[1:]
    if cfg.get("auto_punctuation", False) and out and out[-1] not in ".!?":
        out = out + "."
    return out


def llm_cleanup_text(text: str, cfg: dict) -> str:
    import urllib.request
    if not cfg.get("llm_cleanup_enabled", False):
        return text
    model = (cfg.get("llm_model") or "deepseek-coder:latest").strip()
    endpoint = (cfg.get("llm_endpoint") or "http://127.0.0.1:11434/api/generate").strip()
    prompt_prefix = (cfg.get("llm_prompt") or "").strip()
    if not prompt_prefix:
        prompt_prefix = "Rewrite the dictated text below. Fix grammar, punctuation, capitalization, and remove filler words. Keep the original meaning. Return ONLY the corrected text. Do not ask questions. Do not add explanations."
    prompt = prompt_prefix.replace("{text}", text) + "\n\nCORRECTED TEXT:\n"
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.1, "num_predict": 256},
    }
    data = json.dumps(payload).encode("utf-8")

    def _call():
        req = urllib.request.Request(endpoint, data=data, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8", errors="ignore"))

    try:
        body = _call()
    except Exception as e:
        log(f"LLM cleanup first attempt failed: {e}")
        try:
            subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            time.sleep(2)
            body = _call()
        except Exception as e2:
            log(f"LLM cleanup skipped: {e2}")
            return text
    try:
        out = (body.get("response") or "").strip()
        if not out:
            return text
        for prefix in ("Corrected text:", "Corrected Text:", "CORRECTED TEXT:", "Output:", "Response:"):
            if out.lower().startswith(prefix.lower()):
                out = out[len(prefix):].strip()
        if out.startswith('"') and out.endswith('"') and len(out) > 2:
            out = out[1:-1].strip()
        bad_markers = ["please provide", "could you please", "i need the text", "your request is not clear"]
        if any(m in out.lower() for m in bad_markers):
            log("LLM cleanup returned unhelpful response; using original text")
            return text
        return out or text
    except Exception as e:
        log(f"LLM cleanup parse error: {e}")
        return text


# ---------------------------------------------------------------------------
# Pixel toggle (adapted from Uiverse.io by santhosh_2608 - foolish-elephant-3, MIT)
# ---------------------------------------------------------------------------
class PixelToggle(tk.Canvas):
    def __init__(self, master, width=140, height=76, command=None, bg="#0e0f12", **kwargs):
        super().__init__(master, width=width, height=height, highlightthickness=0, bd=0, bg=bg, cursor="hand2", **kwargs)
        self.command = command
        self._checked = False
        self._anim = None
        self._cw = width
        self._ch = height
        self._pos = 0.0
        self._pad = 8
        self._track_h = 56
        self._track_r = 28
        self._thumb_d = 42
        self._x_off = self._pad + 8
        self._x_on = self._cw - self._pad - 8 - self._thumb_d
        self._hover = False
        self._press = False
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self._draw()

    def get(self) -> bool:
        return self._checked

    def set(self, value: bool, animate: bool = True) -> None:
        self._checked = bool(value)
        target = 1.0 if self._checked else 0.0
        if not animate or abs(target - self._pos) < 0.001:
            self._pos = target
            self._draw()
            return
        self._animate_to(target)

    def _set_hover(self, v: bool) -> None:
        self._hover = v
        if not self._press:
            self._draw()

    def _on_press(self, _e=None):
        self._press = True
        self._draw()

    def _on_release(self, _e=None):
        was = self._press
        self._press = False
        if was:
            self._checked = not self._checked
            self._animate_to(1.0 if self._checked else 0.0)
            if self.command:
                self.command(self._checked)

    def _ease(self, t: float) -> float:
        t = max(0.0, min(1.0, t))
        return 1 - pow(1 - t, 3)

    def _animate_to(self, target: float) -> None:
        if self._anim is not None:
            try:
                self.after_cancel(self._anim)
            except Exception:
                pass
        if not self.winfo_exists():
            self._anim = None
            return
        start = self._pos
        dist = target - start
        if abs(dist) < 0.001:
            self._pos = target
            self._draw()
            return
        steps = 18
        i = 0

        def step():
            nonlocal i
            if not self.winfo_exists():
                self._anim = None
                return
            i += 1
            p = i / steps
            self._pos = start + dist * self._ease(p)
            self._draw()
            if i < steps:
                try:
                    self._anim = self.after(16, step)
                except Exception:
                    self._anim = None
            else:
                self._pos = target
                self._anim = None
                self._draw()

        step()

    def _lerp_color(self, c1: str, c2: str, t: float) -> str:
        def h(c):
            c = c.lstrip("#")
            return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
        a = h(c1)
        b = h(c2)
        r = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
        return f"#{r[0]:02x}{r[1]:02x}{r[2]:02x}"

    def _rounded_rect(self, x1, y1, x2, y2, r, **kw):
        points = [
            x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
            x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
        ]
        return self.create_polygon(points, smooth=True, **kw)

    def _draw_pixel_check(self, cx, cy, size, color):
        s = size / 8
        pts = [(1, 4), (2, 4), (2, 5), (3, 5), (3, 6), (4, 6), (4, 4), (5, 4), (5, 3), (5, 2), (6, 2), (6, 1), (6, 0), (7, 0), (7, 1), (7, 2)]
        for px, py in pts:
            x1 = cx - 4 * s + px * s
            y1 = cy - 3.5 * s + py * s
            self.create_rectangle(x1, y1, x1 + s, y1 + s, fill=color, outline=color)

    def _draw_pixel_x(self, cx, cy, size, color):
        s = size / 8
        pts = [(3, 3), (4, 3), (4, 4), (3, 4), (2, 2), (1, 1), (5, 2), (6, 1), (2, 4), (1, 5), (5, 4), (6, 5)]
        for px, py in pts:
            x1 = cx - 4 * s + px * s
            y1 = cy - 3.5 * s + py * s
            self.create_rectangle(x1, y1, x1 + s, y1 + s, fill=color, outline=color)

    def _draw_face(self, cx, cy, happy: bool, color: str):
        s = 2

        def px(x, y):
            x1 = cx + (x - 8) * s
            y1 = cy + (y - 8) * s
            self.create_rectangle(x1, y1, x1 + s, y1 + s, fill=color, outline=color)

        for (ex, ey) in [(4, 4), (5, 4), (4, 5), (5, 5), (4, 6), (5, 6), (10, 4), (11, 4), (10, 5), (11, 5), (10, 6), (11, 6)]:
            px(ex, ey)
        for (bx, by) in [(3, 2), (4, 2), (5, 2), (10, 2), (11, 2), (12, 2)]:
            px(bx, by)
        if happy:
            for (mx, my) in [(3, 9), (4, 9), (11, 9), (12, 9), (3, 10), (4, 10), (11, 10), (12, 10),
                             (5, 11), (6, 11), (7, 11), (8, 11), (9, 11), (10, 11),
                             (5, 12), (6, 12), (7, 12), (8, 12), (9, 12), (10, 12)]:
                px(mx, my)
        else:
            for (mx, my) in [(3, 11), (4, 11), (11, 11), (12, 11), (3, 12), (4, 12), (11, 12), (12, 12),
                             (5, 9), (6, 9), (7, 9), (8, 9), (9, 9), (10, 9),
                             (5, 10), (6, 10), (7, 10), (8, 10), (9, 10), (10, 10)]:
                px(mx, my)

    def _draw(self) -> None:
        try:
            if not self.winfo_exists():
                return
            self.delete("all")
        except Exception:
            return
        t = self._pos
        track_bg = self._lerp_color("#1a1714", "#121a16", t)
        track_border = self._lerp_color("#3a2f28", "#2a3a32", t)
        x1, y1 = self._pad, (self._ch - self._track_h) // 2
        x2, y2 = self._cw - self._pad, y1 + self._track_h
        self._rounded_rect(x1 - 2, y1 - 2, x2 + 2, y2 + 2, self._track_r + 2, fill=track_border, outline=track_border)
        self._rounded_rect(x1, y1, x2, y2, self._track_r, fill=track_bg, outline="#000000")
        on_color = self._lerp_color("#1f3a33", "#00ffaa", t)
        off_color = self._lerp_color("#ff4f9a", "#3a1f2c", t)
        self._draw_pixel_check(x1 + 26, self._ch // 2, 16, on_color)
        self._draw_pixel_x(x2 - 26, self._ch // 2, 16, off_color)
        travel = self._x_on - self._x_off
        thumb_x = self._x_off + travel * t
        thumb_y = (self._ch - self._thumb_d) // 2
        scale = 0.92 if self._press else (1.06 if self._hover else 1.0)
        d = self._thumb_d * scale
        cx = thumb_x + self._thumb_d / 2
        cy = thumb_y + self._thumb_d / 2
        x1t, y1t, x2t, y2t = cx - d / 2, cy - d / 2, cx + d / 2, cy + d / 2
        thumb_color = self._lerp_color("#ff007f", "#00ffaa", t)
        glow = self._lerp_color("#5a1a3a", "#1a5a40", t)
        self.create_oval(x1t - 2, y1t + 2, x2t + 2, y2t + 6, fill="#000000", outline="")
        self._rounded_rect(x1t - 3, y1t - 3, x2t + 3, y2t + 3, (d + 6) / 2, fill=glow, outline=glow)
        self.create_oval(x1t, y1t, x2t, y2t, fill=thumb_color, outline="#2a241d", width=3)
        self.create_arc(x1t + 5, y1t + 4, x2t - 5, y2t - 10, start=20, extent=140, style="arc", outline="#ffffff", width=2)
        self._draw_face(cx, cy + 1, happy=(t > 0.5), color="#2a241d")


# ---------------------------------------------------------------------------
# Tray icon
# ---------------------------------------------------------------------------
class TrayIcon:
    def __init__(self, hwnd: int, on_command):
        self.hwnd = hwnd
        self.on_command = on_command
        self._icon = None
        self._added = False

    def add(self) -> None:
        hicon = None
        ico = APP_DIR / "icon.ico"
        if ico.exists():
            hicon = user32.LoadImageW(None, str(ico), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if not hicon:
            hicon = user32.LoadIconW(None, IDI_APPLICATION)
        self._icon = hicon
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = self._icon
        nid.szTip = APP_NAME
        self._added = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))

    def update_tip(self, text: str) -> None:
        if not self._added:
            return
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_TIP
        nid.szTip = text[:127]
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def notify(self, title: str, msg: str, kind: int = NIIF_INFO) -> None:
        if not self._added:
            return
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_INFO
        nid.szInfoTitle = title[:63]
        nid.szInfo = msg[:255]
        nid.dwInfoFlags = kind | NIIF_NOSOUND
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def remove(self) -> None:
        if not self._added:
            return
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
        self._added = False

    def show_menu(self, enabled: bool) -> None:
        menu = user32.CreatePopupMenu()
        autostart_on = is_autostart_enabled()
        user32.AppendMenuW(menu, MF_STRING, ID_TRAY_SHOW, "Show Orato")
        toggle_label = "Turn OFF dictation" if enabled else "Turn ON dictation"
        user32.AppendMenuW(menu, MF_STRING, ID_TRAY_TOGGLE_ENABLED, toggle_label)
        user32.AppendMenuW(menu, MF_STRING | (MF_CHECKED if autostart_on else MF_UNCHECKED), ID_TRAY_AUTOSTART, "Start with Windows")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, ID_TRAY_OPEN_CONFIG, "Open config")
        user32.AppendMenuW(menu, MF_STRING, ID_TRAY_OPEN_FOLDER, "Open app folder")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, ID_TRAY_QUIT, "Quit")
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self.hwnd)
        cmd = user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY, pt.x, pt.y, 0, self.hwnd, None)
        user32.DestroyMenu(menu)
        if cmd:
            self.on_command(cmd)


# ---------------------------------------------------------------------------
# Detailed history window
# ---------------------------------------------------------------------------
class HistoryWindow:
    def __init__(self, parent, app):
        self.parent = parent
        self.app = app
        self.win = tk.Toplevel(parent)
        self.win.title("Orato History")
        self.win.configure(bg="#0e0f12")
        self.win.geometry("700x520")
        self.win.resizable(False, False)
        self.win.lift()
        self.win.focus_force()
        self.win.attributes("-topmost", True)
        self.win.after(100, lambda: self.win.attributes("-topmost", False))
        try:
            self.win.iconbitmap(str(APP_DIR / "icon.ico"))
        except Exception:
            pass

        # Header
        hdr = tk.Frame(self.win, bg="#0e0f12", padx=16, pady=14)
        hdr.pack(fill="x")
        tk.Label(hdr, text="HISTORY", font=("Consolas", 20, "bold"), fg="#00ffaa", bg="#0e0f12").pack(side="left")
        tk.Label(hdr, text=f"({len(app.history)} entries)", font=("Consolas", 10), fg="#9ca3af", bg="#0e0f12").pack(side="left", padx=(10, 0))

        # Search
        srch = tk.Frame(self.win, bg="#16171d", padx=12, pady=8)
        srch.pack(fill="x")
        tk.Label(srch, text="Search:", font=("Consolas", 9), fg="#6b7280", bg="#16171d").pack(side="left")
        self.search_var = tk.StringVar()
        search_entry = tk.Entry(srch, textvariable=self.search_var, bg="#0b0c10", fg="#f5f5f5",
                                insertbackground="#00ffaa", relief="flat", font=("Consolas", 10))
        search_entry.pack(side="left", fill="x", expand=True, padx=(8, 0))
        self.search_var.trace_add("write", lambda *_: self._refresh())

        # Listbox with scrollbar
        list_frame = tk.Frame(self.win, bg="#16171d", padx=12, pady=2)
        list_frame.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(
            list_frame,
            bg="#0b0c10",
            fg="#d1d5db",
            selectbackground="#00ffaa",
            selectforeground="#111111",
            highlightthickness=0,
            bd=0,
            font=("Consolas", 10),
            activestyle="none",
        )
        self.listbox.pack(side="left", fill="both", expand=True)
        sb = tk.Scrollbar(list_frame, orient="vertical", command=self.listbox.yview)
        sb.pack(side="right", fill="y")
        self.listbox.config(yscrollcommand=sb.set)
        self.listbox.bind("<<ListboxSelect>>", lambda e: self._show_selected())
        self.listbox.bind("<Double-Button-1>", lambda e: self._copy_selected())

        # Full text preview
        preview_frame = tk.Frame(self.win, bg="#0e0f12", padx=12, pady=8)
        preview_frame.pack(fill="x")
        tk.Label(preview_frame, text="Full text:", font=("Consolas", 9, "bold"), fg="#ff007f", bg="#0e0f12").pack(anchor="w")
        self.preview_text = tk.Text(preview_frame, height=6, bg="#0b0c10", fg="#f5f5f5",
                                    insertbackground="#00ffaa", relief="flat", font=("Consolas", 10),
                                    wrap="word")
        self.preview_text.pack(fill="x")

        # Buttons
        btns = tk.Frame(self.win, bg="#0e0f12", padx=12, pady=10)
        btns.pack(fill="x")

        def mkbtn(text, cmd, bg="#16171d", fg="#f5f5f5", active="#00ffaa"):
            return tk.Button(btns, text=text, command=cmd, font=("Consolas", 9, "bold"), fg=fg, bg=bg,
                             activebackground="#23252c", activeforeground=active, relief="flat", padx=10, pady=5)

        mkbtn("COPY", self._copy_selected).pack(side="left", padx=(0, 6))
        mkbtn("PASTE", self._paste_selected).pack(side="left", padx=(0, 6))
        mkbtn("DELETE", self._delete_selected, bg="#2a1f28", fg="#ff8a8a", active="#ff4f9a").pack(side="left", padx=(0, 6))
        mkbtn("CLEAR ALL", self._clear_all, bg="#2a1f28", fg="#ff8a8a", active="#ff4f9a").pack(side="left", padx=(0, 6))
        mkbtn("EXPORT", self._export).pack(side="left", padx=(0, 6))
        mkbtn("CLOSE", self.win.destroy).pack(side="right")

        self._refresh()

    def _refresh(self):
        self.listbox.delete(0, "end")
        q = (self.search_var.get() or "").lower()
        filtered = [h for h in self.app.history if q in h.get("text", "").lower()] if q else list(self.app.history)
        for item in reversed(filtered):
            ts = item.get("time", "")
            text = item.get("text", "").replace("\n", " ")
            preview = text if len(text) <= 60 else text[:57] + "..."
            self.listbox.insert("end", f"[{ts}] {preview}")
        # update header count
        self.win.title(f"Orato History ({len(self.app.history)} entries)")

    def _selected_index(self):
        sel = self.listbox.curselection()
        if not sel:
            return None
        q = (self.search_var.get() or "").lower()
        filtered = [h for h in self.app.history if q in h.get("text", "").lower()] if q else list(self.app.history)
        idx = int(sel[0])
        return filtered[len(filtered) - 1 - idx]

    def _show_selected(self):
        item = self._selected_index()
        self.preview_text.delete("1.0", "end")
        if item:
            self.preview_text.insert("1.0", item.get("text", ""))

    def _copy_selected(self):
        item = self._selected_index()
        if not item:
            return
        try:
            copy_to_clipboard(item.get("text", ""))
            self.app.set_status("Copied history entry", "#00ffaa")
        except Exception as e:
            self.app.set_status(f"Copy error: {e}", "#ff8a8a")

    def _paste_selected(self):
        item = self._selected_index()
        if not item:
            return
        try:
            copy_to_clipboard(item.get("text", ""))
            time.sleep(0.12)
            send_ctrl_v()
            self.app.set_status("Pasted history entry", "#00ffaa")
        except Exception as e:
            self.app.set_status(f"Paste error: {e}", "#ff8a8a")

    def _delete_selected(self):
        item = self._selected_index()
        if not item:
            return
        try:
            self.app.history = [h for h in self.app.history if h is not item]
            save_history(self.app.history)
            self._refresh()
            self.app.status.load_history_items(self.app.history)
            self.app.set_status("History entry deleted", "#ffcc66")
        except Exception as e:
            self.app.set_status(f"Delete error: {e}", "#ff8a8a")

    def _clear_all(self):
        self.app.history = []
        save_history(self.app.history)
        self._refresh()
        self.app.status.load_history_items(self.app.history)
        self.app.set_status("History cleared", "#ffcc66")

    def _export(self):
        if not self.app.history:
            self.app.set_status("No history to export", "#ffcc66")
            return
        path = APP_DIR / f"orato-history-{time.strftime('%Y%m%d-%H%M%S')}.txt"
        try:
            lines = []
            for item in self.app.history:
                lines.append(f"[{item.get('time', '')}] {item.get('text', '')}")
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.app.set_status("History exported", "#00ffaa")
            try:
                os.startfile(str(path))
            except Exception:
                pass
        except Exception as e:
            self.app.set_status(f"Export error: {e}", "#ff8a8a")


# ---------------------------------------------------------------------------
# Status window (retro UI)
# ---------------------------------------------------------------------------
class StatusWindow:
    def __init__(self, root: tk.Tk, hidden: bool = False):
        self.root = root
        self.root.title(APP_NAME)
        self.root.configure(bg="#0e0f12")
        self.root.resizable(False, False)
        try:
            self.root.iconbitmap(str(APP_DIR / "icon.ico"))
        except Exception:
            pass

        outer = tk.Frame(self.root, bg="#16171d", padx=4, pady=4)
        outer.pack(fill="both", expand=True, padx=14, pady=14)
        inner = tk.Frame(outer, bg="#0e0f12", padx=18, pady=16)
        inner.pack(fill="both", expand=True)

        self.brand = tk.Label(inner, text="ORATO", font=("Consolas", 28, "bold"), fg="#00ffaa", bg="#0e0f12")
        self.brand.pack(pady=(2, 0))

        self.subtitle = tk.Label(inner, text="◄ VOICE-TO-TEXT RECORDER ►", font=("Consolas", 9), fg="#ff007f", bg="#0e0f12")
        self.subtitle.pack(pady=(0, 14))

        tk.Frame(inner, bg="#16171d", height=3).pack(fill="x", pady=(0, 14))

        self.status_var = tk.StringVar(value="READY")
        self.status_label = tk.Label(inner, textvariable=self.status_var, font=("Consolas", 11, "bold"), fg="#f5f5f5", bg="#0e0f12", wraplength=360, justify="center")
        self.status_label.pack(pady=(0, 10))

        self.toggle = PixelToggle(inner, width=140, height=76, command=self._on_toggle_click, bg="#0e0f12")
        self.toggle.pack(pady=6)

        self.mode_label = tk.Label(inner, text="DICTATION: OFF", font=("Consolas", 9), fg="#ff007f", bg="#0e0f12")
        self.mode_label.pack(pady=(2, 10))

        hint_box = tk.Frame(inner, bg="#16171d", padx=10, pady=8)
        hint_box.pack(fill="x", pady=(4, 0))
        tk.Label(hint_box, text="DOUBLE-TAP CAPS LOCK TO START/STOP\nPASTES AT YOUR CURSOR (ANY APP)", font=("Consolas", 9), fg="#8be9a8", bg="#16171d", justify="center").pack()

        # History count + open history button
        self._on_toggle = None
        self._on_open_history = None
        hist_bar = tk.Frame(inner, bg="#0e0f12")
        hist_bar.pack(fill="x", pady=(12, 0))
        self.hist_count_var = tk.StringVar(value="History: 0 entries")
        tk.Label(hist_bar, textvariable=self.hist_count_var, font=("Consolas", 9), fg="#9ca3af", bg="#0e0f12").pack(side="left")
        self.open_hist_btn = tk.Button(hist_bar, text="OPEN HISTORY",
                                       command=lambda: self._on_open_history() if self._on_open_history else None,
                                       font=("Consolas", 8, "bold"), fg="#f5f5f5", bg="#16171d",
                                       activebackground="#23252c", activeforeground="#00ffaa",
                                       relief="flat", padx=10, pady=4)
        self.open_hist_btn.pack(side="right")

        tk.Label(inner, text="minimize to keep running - tray icon to quit", font=("Consolas", 8), fg="#6b7280", bg="#0e0f12").pack(pady=(10, 0))

        self._on_toggle = None
        self._on_open_history = None
        self.root.update_idletasks()
        self._place()
        if hidden:
            self.root.iconify()

    def set_toggle_handler(self, fn):
        self._on_toggle = fn

    def _on_toggle_click(self, checked: bool):
        if self._on_toggle:
            self._on_toggle(checked)

    def set_history_handler(self, fn):
        self._on_history_copy = fn

    def set_enabled(self, enabled: bool) -> None:
        self.toggle.set(enabled, animate=True)
        if enabled:
            self.mode_label.config(text="DICTATION: ON", fg="#00ffaa")
        else:
            self.mode_label.config(text="DICTATION: OFF", fg="#ff007f")

    def set_action_handlers(self, on_copy_last, on_paste_last, on_clear_history, on_open_config):
        self._on_copy_last = on_copy_last
        self._on_paste_last = on_paste_last
        self._on_clear_history = on_clear_history
        self._on_open_config = on_open_config

    def set_extra_handlers(self, on_export_history, on_open_settings):
        self._on_export_history = on_export_history
        self._on_open_settings = on_open_settings

    def set_mic_text(self, name: str) -> None:
        if hasattr(self, "mic_var"):
            self.mic_var.set(f"MIC: {name}")

    def set_history_count(self, count: int) -> None:
        self.hist_count_var.set(f"History: {count} entries")

    def load_history_items(self, items: list[dict]) -> None:
        self.set_history_count(len(items))

    def add_history_item(self, item: dict) -> None:
        self.set_history_count(len(self.app.history) if hasattr(self, "app") and self.app else 0)

    def _place(self) -> None:
        self.root.update_idletasks()
        w = max(self.root.winfo_width(), 460)
        h = max(self.root.winfo_height(), 520)
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = (sw - w) // 2
        y = (sh - h) // 3
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    def show_status(self, text: str, color: str = "#f5f5f5") -> None:
        def _():
            display = text.upper() if len(text) < 60 else text
            self.status_var.set(display)
            self.status_label.config(fg=color)
            is_listening = "listening" in text.lower()
            is_busy = "transcribing" in text.lower()
            if is_listening:
                self.root.configure(bg="#2a0f1a")
                self.status_label.config(fg="#ff4f9a", font=("Consolas", 14, "bold"))
                self.brand.config(fg="#ff4f9a")
            elif is_busy:
                self.root.configure(bg="#1a1a0f")
                self.status_label.config(fg="#ffd36a", font=("Consolas", 12, "bold"))
                self.brand.config(fg="#ffd36a")
            else:
                self.root.configure(bg="#0e0f12")
                self.status_label.config(fg=color, font=("Consolas", 11, "bold"))
                self.brand.config(fg="#00ffaa")
        self.root.after(0, _)

    def show_window(self) -> None:
        def _():
            self.root.deiconify()
            self.root.lift()
            try:
                self.root.focus_force()
            except Exception:
                pass
        self.root.after(0, _)


# ---------------------------------------------------------------------------
# Main application
# ---------------------------------------------------------------------------
GWL_WNDPROC = -4


class App:
    def __init__(self, background: bool = False) -> None:
        self.cfg = load_config()
        self.background = background
        self.recorder = MCIRecorder()
        self.transcriber = WhisperLocalTranscriber(self.cfg)
        self.ui_queue: queue.Queue[tuple[str, str, str]] = queue.Queue()
        self.busy = False
        self._toggle_lock = threading.Lock()
        self.enabled = bool(self.cfg.get("enabled", True))
        self.history = load_history()

        self.root = tk.Tk()
        self.status = StatusWindow(self.root, hidden=background)
        self.status.set_toggle_handler(self.on_toggle_changed)
        self.status._on_open_history = self.open_history_window
        self.status.load_history_items(self.history)
        self.status.set_mic_text(self.cfg.get("input_device_name", "Default microphone"))
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.tray = TrayIcon(int(self.root.winfo_id()), self.on_tray_command)
        self.hotkey = HotkeyController(self._on_double_tap, window_ms=int(self.cfg.get("double_tap_window_ms", 400)))
        self._old_wndproc = None
        self._new_wndproc = WNDPROCTYPE(self._subclass_wndproc)

    def _on_close(self) -> None:
        try:
            self.root.iconify()
        except Exception:
            pass

    def _subclass_wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAYICON:
                if lparam == WM_RBUTTONUP:
                    self.tray.show_menu(self.enabled)
                    return 0
                elif lparam in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    self.status.show_window()
                    return 0
            elif msg == WM_COMMAND:
                cmd = int(wparam) & 0xFFFF
                if cmd:
                    self.on_tray_command(cmd)
                    return 0
        except Exception as e:
            log(f"WndProc error: {e}")
        return user32.CallWindowProcW(self._old_wndproc, hwnd, msg, wparam, lparam)

    def _install_wndproc_hook(self):
        hwnd = int(self.root.winfo_id())
        self._old_wndproc = user32.SetWindowLongPtrW(hwnd, GWL_WNDPROC, ctypes.cast(self._new_wndproc, ctypes.c_void_p))

    def on_tray_command(self, cmd: int) -> None:
        if cmd == ID_TRAY_SHOW:
            self.status.show_window()
        elif cmd == ID_TRAY_TOGGLE_ENABLED:
            self.on_toggle_changed(not self.enabled)
        elif cmd == ID_TRAY_AUTOSTART:
            new_val = not is_autostart_enabled()
            set_autostart(new_val)
            self.cfg["start_with_windows"] = new_val
            save_config(self.cfg)
            self.set_status(f"Start with Windows: {'ON' if new_val else 'OFF'}", "#8be9fd")
            self.tray.notify(APP_NAME, f"Start with Windows {'enabled' if new_val else 'disabled'}.")
        elif cmd == ID_TRAY_OPEN_CONFIG:
            try:
                os.startfile(str(CONFIG_PATH))
            except Exception as e:
                self.set_status(f"Could not open config: {e}", "#ff8a8a")
        elif cmd == ID_TRAY_OPEN_FOLDER:
            try:
                os.startfile(str(APP_DIR))
            except Exception as e:
                self.set_status(f"Could not open folder: {e}", "#ff8a8a")
        elif cmd == ID_TRAY_QUIT:
            self.quit()

    def set_status(self, text: str, color: str = "#f5f5f5") -> None:
        self.ui_queue.put(("status", text, color))

    def _on_double_tap(self) -> None:
        self.ui_queue.put(("toggle_dictation", "", ""))

    def _drain_ui(self) -> None:
        try:
            while True:
                kind, text, color = self.ui_queue.get_nowait()
                if kind == "status":
                    log(text)
                    self.status.show_status(text, color)
                    tip = f"{APP_NAME}: {'ON' if self.enabled else 'OFF'} - {text}"
                    self.tray.update_tip(tip[:127])
                elif kind == "notify":
                    title, msg = (text.split("||", 1) + [""])[:2]
                    self.tray.notify(title, msg)
                elif kind == "toggle_dictation":
                    self.toggle_dictation()
        except queue.Empty:
            pass
        self.root.after(60, self._drain_ui)

    def on_toggle_changed(self, enabled: bool) -> None:
        self.enabled = bool(enabled)
        self.cfg["enabled"] = self.enabled
        save_config(self.cfg)
        if self.enabled:
            try:
                self.hotkey.install()
            except Exception as e:
                self.enabled = False
                self.cfg["enabled"] = False
                save_config(self.cfg)
                self.status.set_enabled(False)
                self.set_status(f"Could not enable hotkey: {e}", "#ff8a8a")
                return
            self.status.set_enabled(True)
            self.set_status("ON - double-tap Caps Lock to start dictation", "#00ffaa")
            self.tray.notify(APP_NAME, "Dictation ON. Double-tap Caps Lock to start/stop.")
        else:
            try:
                if self.recorder.is_recording:
                    self.recorder.force_close()
            except Exception:
                pass
            self.hotkey.uninstall()
            self.busy = False
            self.status.set_enabled(False)
            self.set_status("OFF - dictation disabled", "#ff007f")
            self.tray.notify(APP_NAME, "Dictation OFF.")

    def apply_enabled_state(self) -> None:
        self.status.set_enabled(self.enabled)
        try:
            self.root.attributes("-topmost", bool(self.cfg.get("always_on_top", False)))
        except Exception:
            pass
        if self.enabled:
            try:
                self.hotkey.install()
                self.set_status("ON - double-tap Caps Lock to start dictation", "#00ffaa")
            except Exception as e:
                self.set_status(f"Hotkey error: {e}", "#ff8a8a")
        else:
            self.set_status("OFF - dictation disabled", "#ff007f")

    def _play_beep(self, kind: str) -> None:
        if not winsound or not self.cfg.get("sound_enabled", True):
            return
        def _():
            try:
                if kind == "start":
                    winsound.Beep(740, 60)
                    winsound.Beep(988, 60)
                elif kind == "stop":
                    winsound.Beep(784, 70)
                elif kind == "done":
                    winsound.Beep(988, 50)
                    winsound.Beep(1175, 60)
                elif kind == "error":
                    winsound.Beep(330, 120)
            except Exception:
                pass
        threading.Thread(target=_, daemon=True).start()

    def toggle_dictation(self) -> None:
        if not self.enabled:
            log("Toggle ignored: disabled")
            return
        with self._toggle_lock:
            if self.busy:
                self.set_status("Busy transcribing, please wait...", "#ffd36a")
                return
            log(f"Toggle dictation: recording={self.recorder.is_recording} busy={self.busy}")
            if not self.recorder.is_recording:
                self._start_recording()
            else:
                self._stop_and_transcribe_async()

    def _start_recording(self) -> None:
        try:
            self.recorder.start(TEMP_WAV)
            self._play_beep("start")
            self.set_status("● LISTENING... (double-tap Caps Lock to stop)", "#00ffaa")
            self.tray.update_tip(f"{APP_NAME}: LISTENING...")
        except Exception as e:
            log(f"Record start error: {e}")
            self._play_beep("error")
            self.set_status(f"Mic error: {e}", "#ff8a8a")
            self.tray.notify(APP_NAME, f"Mic error: {e}")

    def _stop_and_transcribe_async(self) -> None:
        try:
            wav_path = self.recorder.stop()
        except Exception as e:
            log(f"Record stop error: {e}")
            self._play_beep("error")
            self.set_status(f"Mic error: {e}", "#ff8a8a")
            return
        if not wav_path:
            self._play_beep("error")
            self.set_status("No audio captured", "#ffcc66")
            return
        if wav_path.stat().st_size < 9600:
            self._play_beep("error")
            self.set_status("Recording too short", "#ffcc66")
            try:
                wav_path.unlink()
            except OSError:
                pass
            return
        self.busy = True
        self._play_beep("stop")
        self.set_status("… TRANSCRIBING LOCALLY...", "#ffd36a")
        threading.Thread(target=self._transcribe_worker, args=(wav_path,), daemon=True).start()

    def on_history_copy(self, index: int) -> None:
        items = self.history[-200:]
        if not items:
            return
        real_index = len(items) - 1 - index
        if real_index < 0 or real_index >= len(items):
            return
        text = items[real_index].get("text", "")
        if not text:
            return
        try:
            copy_to_clipboard(text)
            self.set_status("Copied from history", "#8be9fd")
        except Exception as e:
            self.set_status(f"Copy error: {e}", "#ff8a8a")

    def open_history_window(self) -> None:
        HistoryWindow(self.root, self)

    def copy_last(self) -> None:
        if not self.history:
            self.set_status("No history yet", "#ffcc66")
            return
        text = self.history[-1].get("text", "")
        if not text:
            self.set_status("No history yet", "#ffcc66")
            return
        try:
            copy_to_clipboard(text)
            self.set_status("Last transcript copied", "#8be9fd")
        except Exception as e:
            self.set_status(f"Copy error: {e}", "#ff8a8a")

    def paste_last(self) -> None:
        if not self.history:
            self.set_status("No history yet", "#ffcc66")
            return
        text = self.history[-1].get("text", "")
        if not text:
            self.set_status("No history yet", "#ffcc66")
            return
        try:
            copy_to_clipboard(text)
            time.sleep(0.12)
            send_ctrl_v()
            self.set_status("Pasted last transcript", "#8be9fd")
        except Exception as e:
            self.set_status(f"Paste error: {e}", "#ff8a8a")

    def clear_history(self) -> None:
        self.history = []
        save_history(self.history)
        self.status.load_history_items(self.history)
        self.set_status("History cleared", "#ffcc66")

    def export_history(self) -> None:
        if not self.history:
            self.set_status("No history to export", "#ffcc66")
            return
        path = APP_DIR / f"orato-history-{time.strftime('%Y%m%d-%H%M%S')}.txt"
        try:
            lines = []
            for item in self.history:
                lines.append(f"[{item.get('time', '')}] {item.get('text', '')}")
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.set_status("History exported", "#8be9fd")
            try:
                os.startfile(str(path))
            except Exception:
                pass
        except Exception as e:
            self.set_status(f"Export error: {e}", "#ff8a8a")

    def open_config(self) -> None:
        try:
            os.startfile(str(CONFIG_PATH))
        except Exception as e:
            self.set_status(f"Could not open config: {e}", "#ff8a8a")

    def open_settings(self) -> None:
        def _():
            if getattr(self, "_settings_win", None) and self._settings_win.winfo_exists():
                self._settings_win.lift()
                return
            win = tk.Toplevel(self.root)
            self._settings_win = win
            win.title("Orato Settings")
            win.configure(bg="#0e0f12")
            win.geometry("560x660")
            win.resizable(False, False)

            frm = tk.Frame(win, bg="#0e0f12", padx=16, pady=14)
            frm.pack(fill="both", expand=True)
            tk.Label(frm, text="SETTINGS", font=("Consolas", 16, "bold"), fg="#00ffaa", bg="#0e0f12").pack(anchor="w")
            tk.Label(frm, text="Changes save to config.json (local only).", font=("Consolas", 9), fg="#9ca3af", bg="#0e0f12").pack(anchor="w", pady=(0, 10))

            vars_map = {}
            def add_check(key, label):
                v = tk.BooleanVar(value=bool(self.cfg.get(key, False)))
                vars_map[key] = v
                tk.Checkbutton(frm, text=label, variable=v, bg="#0e0f12", fg="#f5f5f5", selectcolor="#16171d",
                               activebackground="#0e0f12", activeforeground="#00ffaa", font=("Consolas", 10), anchor="w").pack(fill="x", pady=2)

            add_check("paste_after_transcribe", "Paste automatically at cursor (Ctrl+V)")
            add_check("remove_fillers", "Remove filler words (um/uh/like...)")
            add_check("auto_capitalize", "Auto-capitalize first letter")
            add_check("auto_punctuation", "Auto punctuation (add final period)")
            add_check("voice_commands", "Voice commands (comma, new line, period, etc.)")
            add_check("keep_history", "Save transcription history")
            add_check("start_with_windows", "Start with Windows")
            add_check("sound_enabled", "Beep sounds (start/stop/done)")
            add_check("always_on_top", "Keep Orato window always on top")
            add_check("llm_cleanup_enabled", "Use local Ollama AI to clean/correct text (deepseek-coder)")

            tk.Label(frm, text="Language (whisper code, e.g. en, hi, auto):", font=("Consolas", 9), fg="#9ca3af", bg="#0e0f12").pack(anchor="w", pady=(10, 2))
            lang_var = tk.StringVar(value=str(self.cfg.get("language", "en")))
            tk.Entry(frm, textvariable=lang_var, bg="#16171d", fg="#f5f5f5", insertbackground="#00ffaa", relief="flat", font=("Consolas", 10)).pack(fill="x")

            tk.Label(frm, text="Hotkey mode (double_tap_capslock):", font=("Consolas", 9), fg="#9ca3af", bg="#0e0f12").pack(anchor="w", pady=(10, 2))
            mode_var = tk.StringVar(value=str(self.cfg.get("hotkey_mode", "double_tap_capslock")))
            tk.Entry(frm, textvariable=mode_var, bg="#16171d", fg="#f5f5f5", insertbackground="#00ffaa", relief="flat", font=("Consolas", 10)).pack(fill="x")

            tk.Label(frm, text="Microphone input:", font=("Consolas", 9), fg="#9ca3af", bg="#0e0f12").pack(anchor="w", pady=(10, 2))
            devices = list_input_devices()
            device_names = [d["name"] for d in devices]
            current_name = str(self.cfg.get("input_device_name", "Default microphone"))
            if current_name not in device_names:
                device_names.insert(0, current_name)
            mic_var = tk.StringVar(value=current_name)
            mic_menu = tk.OptionMenu(frm, mic_var, *device_names)
            mic_menu.config(bg="#16171d", fg="#f5f5f5", highlightthickness=0, relief="flat", font=("Consolas", 9), activebackground="#23252c", activeforeground="#00ffaa")
            mic_menu.pack(fill="x")

            force_mic_var = tk.BooleanVar(value=bool(self.cfg.get("force_preferred_input_device", False)))
            tk.Checkbutton(frm, text="Force this microphone every time (do not fall back)", variable=force_mic_var, bg="#0e0f12", fg="#f5f5f5",
                           selectcolor="#16171d", activebackground="#0e0f12", activeforeground="#00ffaa", font=("Consolas", 9), anchor="w").pack(fill="x", pady=(4, 0))

            tk.Label(frm, text="Ollama model for AI cleanup:", font=("Consolas", 9), fg="#9ca3af", bg="#0e0f12").pack(anchor="w", pady=(10, 2))
            llm_model_var = tk.StringVar(value=str(self.cfg.get("llm_model", "deepseek-coder:latest")))
            tk.Entry(frm, textvariable=llm_model_var, bg="#16171d", fg="#f5f5f5", insertbackground="#00ffaa", relief="flat", font=("Consolas", 10)).pack(fill="x")

            tk.Label(frm, text="Personal dictionary (JSON object: {\"spoken\": \"Replacement\"}):", font=("Consolas", 9), fg="#9ca3af", bg="#0e0f12").pack(anchor="w", pady=(10, 2))
            dict_txt = tk.Text(frm, height=5, bg="#16171d", fg="#f5f5f5", insertbackground="#00ffaa", relief="flat", font=("Consolas", 9))
            dict_txt.pack(fill="x")
            dict_txt.insert("1.0", json.dumps(self.cfg.get("dictionary", {}), ensure_ascii=False, indent=2))

            tk.Label(frm, text="Snippets (JSON object: {\"my email\": \"me@example.com\"}):", font=("Consolas", 9), fg="#9ca3af", bg="#0e0f12").pack(anchor="w", pady=(10, 2))
            snip_txt = tk.Text(frm, height=5, bg="#16171d", fg="#f5f5f5", insertbackground="#00ffaa", relief="flat", font=("Consolas", 9))
            snip_txt.pack(fill="x")
            snip_txt.insert("1.0", json.dumps(self.cfg.get("snippets", {}), ensure_ascii=False, indent=2))

            def save():
                for k, v in vars_map.items():
                    self.cfg[k] = bool(v.get())
                self.cfg["language"] = lang_var.get().strip() or "en"
                self.cfg["hotkey_mode"] = mode_var.get().strip() or "double_tap_capslock"
                self.cfg["llm_model"] = llm_model_var.get().strip() or "deepseek-coder:latest"
                selected_mic = mic_var.get().strip() or "Default microphone"
                self.cfg["input_device_name"] = selected_mic
                self.cfg["preferred_input_device_name"] = selected_mic
                self.cfg["force_preferred_input_device"] = bool(force_mic_var.get())
                dev_id = -1
                for d in list_input_devices():
                    if d["name"] == selected_mic:
                        dev_id = int(d["id"])
                        break
                self.cfg["input_device_id"] = dev_id
                try:
                    self.recorder.set_device(dev_id)
                except Exception:
                    pass
                try:
                    d = json.loads(dict_txt.get("1.0", "end").strip() or "{}")
                    if isinstance(d, dict):
                        self.cfg["dictionary"] = d
                except Exception:
                    self.set_status("Dictionary JSON invalid", "#ff8a8a")
                    return
                try:
                    d = json.loads(snip_txt.get("1.0", "end").strip() or "{}")
                    if isinstance(d, dict):
                        self.cfg["snippets"] = d
                except Exception:
                    self.set_status("Snippets JSON invalid", "#ff8a8a")
                    return
                save_config(self.cfg)
                try:
                    set_autostart(bool(self.cfg.get("start_with_windows", False)))
                except Exception:
                    pass
                try:
                    self.root.attributes("-topmost", bool(self.cfg.get("always_on_top", False)))
                except Exception:
                    pass
                self.set_status("Settings saved", "#00ffaa")
                win.destroy()

            btnrow = tk.Frame(frm, bg="#0e0f12")
            btnrow.pack(fill="x", pady=(12, 0))
            tk.Button(btnrow, text="SAVE", command=save, font=("Consolas", 10, "bold"), fg="#111", bg="#00ffaa", relief="flat", padx=14, pady=6).pack(side="left")
            tk.Button(btnrow, text="CLOSE", command=win.destroy, font=("Consolas", 10), fg="#f5f5f5", bg="#16171d", relief="flat", padx=14, pady=6).pack(side="left", padx=8)

        self.root.after(0, _)

    def _transcribe_worker(self, wav_path: Path) -> None:
        try:
            text = self.transcriber.transcribe(wav_path)
            text = apply_text_rules(text, self.cfg)
            if not text:
                self.set_status("No speech detected", "#ffcc66")
                return
            if self.cfg.get("llm_cleanup_enabled", False):
                self.set_status("Cleaning with local AI...", "#ffd36a")
                cleaned = llm_cleanup_text(text, self.cfg)
                if cleaned:
                    text = cleaned.strip()
            copy_to_clipboard(text)
            if self.cfg.get("paste_after_transcribe", True):
                time.sleep(0.15)
                send_ctrl_v()
            self._play_beep("done")
            preview = text if len(text) <= 90 else text[:87] + "..."
            self.set_status(f"Pasted: {preview}", "#8be9fd")
            if self.cfg.get("keep_history", True):
                self._add_history(text)
        except Exception as e:
            log(f"Transcribe error: {e}")
            self.set_status(f"Error: {e}", "#ff8a8a")
            self.tray.notify(APP_NAME, f"Error: {e}")
        finally:
            self.busy = False
            try:
                if wav_path.exists():
                    wav_path.unlink()
            except OSError:
                pass

    def _add_history(self, text: str) -> None:
        item = {"time": time.strftime("%H:%M:%S"), "text": text}
        self.history.append(item)
        self.history = self.history[-200:]
        save_history(self.history)
        self.status.set_history_count(len(self.history))

        def _():
            self.status.add_history_item(item)
        self.root.after(0, _)

    def quit(self) -> None:
        log("Quitting")
        try:
            self.recorder.force_close()
        except Exception:
            pass
        try:
            self.hotkey.uninstall()
        except Exception:
            pass
        try:
            self.tray.remove()
        except Exception:
            pass
        try:
            self.root.after(0, self.root.destroy)
        except Exception:
            pass

    def run(self) -> None:
        if not acquire_single_instance():
            ctypes.windll.user32.MessageBoxW(None, f"{APP_NAME} is already running.\n\nDouble-tap Caps Lock to dictate (when ON).", APP_NAME, 0x40)
            return
        self._install_wndproc_hook()
        self.tray.add()
        self._drain_ui()
        self.apply_enabled_state()
        self.tray.notify(APP_NAME, "Orato is running. Double-tap Caps Lock to dictate when ON.")
        log("App started")
        try:
            self.root.mainloop()
        finally:
            try:
                self.recorder.force_close()
            except Exception:
                pass
            try:
                self.hotkey.uninstall()
            except Exception:
                pass
            try:
                self.tray.remove()
            except Exception:
                pass


def main() -> None:
    background = "--background" in sys.argv
    os.chdir(str(APP_DIR))
    app = App(background=background)
    app.run()


if __name__ == "__main__":
    main()
