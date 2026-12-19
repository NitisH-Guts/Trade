"""JARVIS one-click launcher.

Double-click the JARVIS shortcut (made by install_shortcut.py) and this:
  1. starts the JARVIS server in the background (no black console window),
     unless it is already running,
  2. opens JARVIS in its own app window (Edge or Chrome "app mode": no tabs, no address bar),
  3. stops the server when you close that window, if this launcher started it.

The server's console output goes to jarvis/.cache/jarvis.log.
Nothing here sends anything or touches your notes. It only starts and stops JARVIS.
"""
import os
import shutil
import socket
import subprocess
import sys
import time
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                     # .../jarvis
MAIN = os.path.join(ROOT, "agent", "main.py")
CACHE = os.path.join(ROOT, ".cache")
LOG = os.path.join(CACHE, "jarvis.log")
PROFILE = os.path.join(CACHE, "app-window")      # separate browser profile: remembers the mic permission
WIN = os.name == "nt"


def _env_port():
    port = os.environ.get("JARVIS_PORT", "")
    try:
        for line in open(os.path.join(ROOT, ".env"), encoding="utf-8"):
            k, _, v = line.strip().partition("=")
            if k.strip() == "JARVIS_PORT" and not port:
                port = v.strip().strip('"\'')
    except OSError:
        pass
    return int(port or 8730)


PORT = _env_port()
URL = f"http://127.0.0.1:{PORT}"


def alert(msg):
    if WIN:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, "JARVIS", 0x10)
    else:
        print("JARVIS: " + msg, file=sys.stderr)


def up():
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=0.3):
            return True
    except OSError:
        return False


def console_python():
    """python.exe, not pythonw.exe: the server's own child processes (the claude CLI)
    then share one hidden console instead of each flashing a window."""
    exe = sys.executable
    if os.path.basename(exe).lower() == "pythonw.exe":
        cand = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.exists(cand):
            return cand
    return exe


def start_server():
    os.makedirs(CACHE, exist_ok=True)
    log = open(LOG, "w", encoding="utf-8", errors="replace")
    env = dict(os.environ, JARVIS_OPEN="0", PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    flags = subprocess.CREATE_NO_WINDOW if WIN else 0
    return subprocess.Popen([console_python(), MAIN], cwd=ROOT, env=env, stdout=log,
                            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=flags)


def stop_server(proc):
    if proc is None or proc.poll() is not None:
        return
    if WIN:   # the whole tree, so warm claude processes go too
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                       capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        proc.terminate()


def find_browser():
    names = []
    if WIN:
        for base in filter(None, (os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES"),
                                  os.environ.get("LOCALAPPDATA"))):
            names += [os.path.join(base, r"Microsoft\Edge\Application\msedge.exe"),
                      os.path.join(base, r"Google\Chrome\Application\chrome.exe")]
    else:
        names += [shutil.which(n) or "" for n in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser")]
        names.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    return next((n for n in names if n and os.path.exists(n)), None)


def open_window():
    """Returns a process that lives as long as the window, or None if we fell back to a tab."""
    browser = find_browser()
    if not browser:
        webbrowser.open(URL)
        return None
    return subprocess.Popen([browser, f"--app={URL}", f"--user-data-dir={PROFILE}",
                             "--window-size=1320,860", "--no-first-run", "--no-default-browser-check"])


def main():
    started = None
    if not up():
        if not os.path.exists(MAIN):
            return alert(f"Can't find {MAIN}.\nRun install_shortcut.py again from the Trade folder.")
        started = start_server()
        deadline = time.time() + 60          # indexing the notes + checking Claude can take a few seconds
        while not up():
            if started.poll() is not None or time.time() > deadline:
                stop_server(started)
                return alert("JARVIS didn't start. Details are in:\n" + LOG)
            time.sleep(0.25)
    win = open_window()
    if win is None:
        if started:      # plain browser tab: we can't tell when it closes, so leave the server running
            alert("Opened JARVIS in your browser.\nTo stop it later, close the "
                  "'python' process in Task Manager, or just restart the PC.")
        return
    started_at = time.time()
    win.wait()
    if started and time.time() - started_at < 3:
        # the browser handed the window to an already-running copy and exited at once;
        # keep the server so the window keeps working
        return
    stop_server(started)


if __name__ == "__main__":
    main()
