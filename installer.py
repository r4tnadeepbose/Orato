import os, shutil, subprocess, sys, ctypes, time
from pathlib import Path
APP = "Orato"
def msg(text, title=APP, flags=0x40):
    ctypes.windll.user32.MessageBoxW(None, text, title, flags)
def resource_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "payload"
    return Path(__file__).resolve().parent / "payload"
def _kill_running():
    for _ in range(4):
        subprocess.run(["taskkill", "/IM", "Orato.exe", "/F", "/T"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        time.sleep(0.6)
        # if still running, wait a bit more
        try:
            out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Orato.exe"], capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if "Orato.exe" not in (out.stdout or ""):
                return
        except Exception:
            return
    time.sleep(1.0)


def _copy_with_retry(src: Path, dst: Path, attempts: int = 8):
    last = None
    for i in range(attempts):
        try:
            shutil.copy2(src, dst)
            return
        except PermissionError as e:
            last = e
            _kill_running()
            time.sleep(0.8 + i * 0.3)
    if last:
        raise last


def main():
    src = resource_dir()
    if not src.exists():
        msg(f"Installer payload not found:\n{src}", "Orato Setup", 0x10)
        return 1
    dst = Path(os.environ["LOCALAPPDATA"]) / "Orato"
    _kill_running()
    (dst / "bin").mkdir(parents=True, exist_ok=True)
    (dst / "models").mkdir(parents=True, exist_ok=True)
    for name in ["Orato.exe", "config.json", "icon.ico", "sound.wav"]:
        s = src / name
        if s.exists():
            _copy_with_retry(s, dst / name)
    for folder in ["bin", "models"]:
        sdir = src / folder
        if sdir.exists():
            for f in sdir.iterdir():
                if f.is_file():
                    _copy_with_retry(f, dst / folder / f.name)
    ps = r"""
$ws=New-Object -ComObject WScript.Shell
$dst=$env:LOCALAPPDATA + '\Orato'
$desktop=[Environment]::GetFolderPath('Desktop') + '\Orato.lnk'
$s=$ws.CreateShortcut($desktop)
$s.TargetPath=$dst+'\Orato.exe'; $s.WorkingDirectory=$dst; $s.IconLocation=$dst+'\icon.ico'; $s.Description='Orato - double-tap Caps Lock to dictate'; $s.Save()
$start=$env:APPDATA + '\Microsoft\Windows\Start Menu\Programs\Orato.lnk'
$s2=$ws.CreateShortcut($start)
$s2.TargetPath=$dst+'\Orato.exe'; $s2.WorkingDirectory=$dst; $s2.IconLocation=$dst+'\icon.ico'; $s2.Description='Orato - double-tap Caps Lock to dictate'; $s2.Save()
"""
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    uninstaller = dst / "Uninstall Orato.cmd"
    uninstaller.write_text(r"""@echo off
setlocal
echo Uninstalling Orato...
taskkill /IM Orato.exe /F >nul 2>nul
del /Q "%USERPROFILE%\Desktop\Orato.lnk" >nul 2>nul
del /Q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Orato.lnk" >nul 2>nul
set "DST=%LOCALAPPDATA%\Orato"
cd /d "%TEMP%"
if exist "%DST%" rmdir /S /Q "%DST%"
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Orato" /f >nul 2>nul
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v Orato /f >nul 2>nul
echo Orato uninstalled.
pause
""", encoding="ascii")
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Orato"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "Orato")
            winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, "1.0.0")
            winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, "Orato")
            winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(dst))
            winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, str(dst / "Orato.exe"))
            winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, f'cmd.exe /c "{uninstaller}"')
            winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
    except Exception:
        pass
    try:
        subprocess.Popen([str(dst / "Orato.exe")], cwd=str(dst))
    except Exception:
        pass
    msg("Orato has been installed.\n\n- Desktop shortcut created\n- Start Menu entry created\n- App launched\n\nUse: turn ON, then double-tap Caps Lock to start/stop dictation.\nYou can pin Orato to the taskbar from the shortcut or running app.", "Orato Setup")
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
