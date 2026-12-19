"""Make the one-click JARVIS shortcut. Run it once:

    python jarvis\\app\\install_shortcut.py

It puts a "JARVIS" icon on your Desktop and in the Start menu (so you can also pin it to the
taskbar: right-click it in Start, then "Pin to taskbar"). Double-click it and JARVIS opens in
its own window; close the window and JARVIS stops.

It writes three things and nothing else: the two shortcuts, and an icon file in jarvis/.cache.
Running it again just refreshes them. Windows only.
"""
import math
import os
import struct
import subprocess
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LAUNCHER = os.path.join(HERE, "launch.pyw")
ICON = os.path.join(ROOT, ".cache", "jarvis.ico")


def png(size=256):
    """An arc-reactor ring, drawn pixel by pixel (no image libraries needed)."""
    c = (size - 1) / 2
    rows = []
    for y in range(size):
        row = bytearray([0])                       # PNG filter byte
        for x in range(size):
            dx, dy = x - c, y - c
            r = math.hypot(dx, dy) / c             # 0 at centre, 1 at edge
            a = 0.0
            col = (60, 220, 255)
            if r <= 1.0:
                a = 1.0
                col = (6, 14, 22)                  # dark disc
                ang = (math.degrees(math.atan2(dy, dx)) + 360) % 360
                if 0.78 <= r <= 0.9 and (ang % 30) < 24:     # segmented outer ring
                    col = (60, 220, 255)
                elif 0.62 <= r <= 0.68:                      # thin inner ring
                    col = (40, 160, 200)
                elif r < 0.36:                               # glowing core
                    g = 1 - r / 0.36
                    col = (int(120 + 135 * g), int(225 + 30 * g), 255)
                if r > 0.97:                                 # soft edge
                    a = (1.0 - r) / 0.03
            row += bytes((*col, max(0, min(255, int(a * 255)))))
        rows.append(bytes(row))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
            + chunk(b"IEND", b""))


def write_icon():
    os.makedirs(os.path.dirname(ICON), exist_ok=True)
    data = png(256)
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(data), 6 + 16)   # 0 = 256 px
    with open(ICON, "wb") as f:
        f.write(header + entry + data)


PS = r"""
$sh = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
  $s = $sh.CreateShortcut((Join-Path $dir 'JARVIS.lnk'))
  $s.TargetPath = $env:J_TARGET
  $s.Arguments = '"' + $env:J_LAUNCHER + '"'
  $s.WorkingDirectory = $env:J_ROOT
  $s.IconLocation = $env:J_ICON + ',0'
  $s.Description = 'JARVIS - your assistant'
  $s.Save()
  Write-Output (Join-Path $dir 'JARVIS.lnk')
}
"""


def main():
    if os.name != "nt":
        sys.exit("This makes a Windows shortcut. On Mac/Linux run: python3 jarvis/app/launch.pyw")
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pythonw):
        sys.exit(f"Can't find pythonw.exe next to {sys.executable}. Reinstall Python from python.org.")
    write_icon()
    env = dict(os.environ, J_TARGET=pythonw, J_LAUNCHER=LAUNCHER, J_ROOT=ROOT, J_ICON=ICON)
    out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", PS],
                         env=env, capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit("Couldn't make the shortcut:\n" + out.stderr.strip())
    print("Made the JARVIS shortcut:")
    for line in out.stdout.strip().splitlines():
        print("  " + line)
    print("Double-click JARVIS on your Desktop. Close its window to stop it.")


if __name__ == "__main__":
    main()
