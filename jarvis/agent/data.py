"""
THE ONLY FILE THAT TOUCHES YOUR REAL DATA.

Everything else in JARVIS asks this module for files. That keeps three promises
checkable in one place:

  * JARVIS_DEMO is read here and nowhere else. Default is demo — you opt IN to
    your real life by setting JARVIS_DEMO=0.
  * Your folders are opened read-only. Nothing here writes, moves or deletes
    them. The one write in this file is the demo fixtures' version stamp under
    data/demo/. (memory.py writes to memory/; that's where your facts go.)
  * A path is only ever read if it resolves inside one of the configured roots,
    so a symlink or a crafted "../" can't walk out of them.
"""
import datetime as dt
import json
import os
import re
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # jarvis/
DEMO_DIR = os.path.join(ROOT, "data", "demo")
DEMO_ROOTS = ("Channel", "Brands", "Notes")     # the demo's stand-ins for your real folders

TEXT_EXT = {".md", ".markdown", ".txt"}
PDF_EXT = {".pdf"}
SKIP_DIRS = {"node_modules", ".git", ".obsidian", ".trash", "__pycache__", ".venv", "venv"}
MAX_BYTES = 2 * 1024 * 1024


def load_env(path=None):
    """Tiny .env reader (no dependency). Existing environment variables win."""
    path = path or os.path.join(ROOT, ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key, val = key.strip(), val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


def demo_mode():
    return os.environ.get("JARVIS_DEMO", "1").strip() != "0"


def roots():
    """The folders JARVIS may read. Demo: the generated fixtures. Real: JARVIS_FOLDERS."""
    if demo_mode():
        return [os.path.join(DEMO_DIR, d) for d in DEMO_ROOTS]
    raw = os.environ.get("JARVIS_FOLDERS", "")
    out = []
    for part in re.split("[" + re.escape(os.pathsep) + r"\n]", raw):   # ";" on Windows, ":" elsewhere
        part = part.strip()
        if part:
            out.append(os.path.realpath(os.path.expanduser(part)))
    return out


def _demo_stamp():
    """Fingerprint of the generator, so demo data rebuilds when the generator changes."""
    import hashlib
    with open(os.path.join(ROOT, "data", "generate_demo.py"), "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:16]


def ensure_demo():
    """Demo data is generated, not committed. Build it on first run, and again after updates."""
    if not demo_mode():
        return
    stamp_file = os.path.join(DEMO_DIR, "_feeds", "stamp")
    try:
        with open(stamp_file, encoding="utf-8") as fh:
            current = fh.read().strip() == _demo_stamp()
    except OSError:
        current = False
    if not current:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "generate_demo", os.path.join(ROOT, "data", "generate_demo.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.main(quiet=True)
        os.makedirs(os.path.dirname(stamp_file), exist_ok=True)
        with open(stamp_file, "w", encoding="utf-8") as fh:     # demo fixtures only, never your folders
            fh.write(_demo_stamp())


def describe():
    if demo_mode():
        return "demo fixtures (JARVIS_DEMO=1)"
    rs = roots()
    return f"{len(rs)} real folder(s), read-only" if rs else "no folders set (JARVIS_FOLDERS is empty)"


def _inside(path, rs):
    real = os.path.realpath(path)
    return any(real == r or real.startswith(r.rstrip(os.sep) + os.sep) for r in rs)


def iter_files():
    """Yield (root, abs_path, rel_path, size) for every readable note. Never follows symlinks."""
    rs = [os.path.realpath(r) for r in roots()]
    for root in rs:
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames
                                 if d not in SKIP_DIRS and not d.startswith("."))
            for name in sorted(filenames):
                ext = os.path.splitext(name)[1].lower()
                if ext not in TEXT_EXT and ext not in PDF_EXT:
                    continue
                path = os.path.join(dirpath, name)
                if os.path.islink(path) or not _inside(path, rs):
                    continue
                try:
                    size = os.path.getsize(path)
                except OSError:
                    continue
                if size > MAX_BYTES:
                    continue
                yield root, path, os.path.relpath(path, root), size


def read_text(path):
    """Read one note as text. Read-only, and only from inside the roots."""
    if not _inside(path, [os.path.realpath(r) for r in roots()]):
        raise PermissionError("outside the configured folders")
    with open(path, "rb") as fh:           # 'rb': this file never opens anything for writing
        raw = fh.read(MAX_BYTES + 1)
    if path.lower().endswith(".pdf"):
        return pdf_text(raw)
    return raw.decode("utf-8", errors="replace")


# ── PDF text, standard library only ───────────────────────────────
# Handles the common case: text-based PDFs with uncompressed or Flate-compressed
# content streams using Tj / TJ / ' / " operators. Scanned PDFs (images) and
# exotic font encodings come back empty or garbled — those need OCR or a real
# PDF library, which this build deliberately does not install.

_STREAM = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.S)
_TEXT_BLOCK = re.compile(rb"BT(.*?)ET", re.S)
_TOKENS = re.compile(rb"\((?:\\.|[^\\)])*\)\s*(?:Tj|'|\")|\[(?:[^\]]*)\]\s*TJ|T\*|Td|TD", re.S)
_STR = re.compile(rb"\(((?:\\.|[^\\)])*)\)", re.S)
_ESC = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f",
        b"(": b"(", b")": b")", b"\\": b"\\"}


def _unescape(s):
    out, i = bytearray(), 0
    while i < len(s):
        c = s[i:i + 1]
        if c == b"\\" and i + 1 < len(s):
            nxt = s[i + 1:i + 2]
            if nxt in _ESC:
                out += _ESC[nxt]; i += 2; continue
            m = re.match(rb"[0-7]{1,3}", s[i + 1:i + 4])
            if m:
                out.append(int(m.group(), 8) & 0xFF); i += 1 + len(m.group()); continue
            i += 2; continue
        out += c; i += 1
    return bytes(out)


def pdf_text(raw):
    chunks = []
    for m in _STREAM.finditer(raw):
        body = m.group(1)
        try:
            body = zlib.decompress(body)
        except zlib.error:
            pass
        for block in _TEXT_BLOCK.finditer(body):
            line = []
            for tok in _TOKENS.finditer(block.group(1)):
                t = tok.group()
                if t in (b"T*", b"Td", b"TD"):
                    if line:
                        chunks.append(b"".join(line)); line = []
                    continue
                line.extend(_unescape(s.group(1)) for s in _STR.finditer(t))
            if line:
                chunks.append(b"".join(line))
    return "\n".join(c.decode("latin-1", errors="replace") for c in chunks).strip()


# ── inbox, calendar, today ────────────────────────────────────────
# Demo: fixtures from data/demo/_feeds. Real mode: nothing is connected yet, and
# the callers say so out loud rather than pretending the inbox is empty.

def _feeds():
    path = os.path.join(DEMO_DIR, "_feeds", "feeds.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def today():
    """Demo runs on the demo world's fixed date, so answers stay reproducible."""
    if demo_mode():
        f = _feeds()
        if f.get("today"):
            return dt.date.fromisoformat(f["today"])
    return dt.date.today()


def inbox():
    """List of messages (read-only), or None when no inbox is connected."""
    return _feeds().get("inbox") if demo_mode() else None


def calendar():
    """Today's events, or None when no calendar is connected."""
    return _feeds().get("calendar") if demo_mode() else None
