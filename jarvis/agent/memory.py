"""
Writes to memory/ and nowhere else.

One fact per file, dated, plain markdown — readable in any editor, deletable by
hand. The path is built here from a slug, never taken from the model, and is
checked to resolve inside memory/ before anything is written.
"""
import datetime as dt
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEMORY_DIR = os.path.join(ROOT, "memory")
MAX_FACT = 500


def _slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (s[:48].rstrip("-") or "fact")


def remember(fact, today=None):
    """Write one fact. Returns (filename, fact_as_written). Raises on empty input."""
    fact = " ".join(str(fact or "").split())[:MAX_FACT]
    if not fact:
        raise ValueError("nothing to remember")
    day = (today or dt.date.today()).isoformat()
    os.makedirs(MEMORY_DIR, exist_ok=True)
    base = f"{day}-{_slug(fact)}"
    name, n = base + ".md", 2
    while os.path.exists(os.path.join(MEMORY_DIR, name)):
        name = f"{base}-{n}.md"; n += 1
    path = os.path.realpath(os.path.join(MEMORY_DIR, name))
    if os.path.dirname(path) != os.path.realpath(MEMORY_DIR):
        raise PermissionError("memory writes are confined to memory/")
    with open(path, "x", encoding="utf-8") as fh:          # 'x': never overwrite
        fh.write(f"---\ntype: memory\ndate: {day}\n---\n\n{fact}\n")
    return name, fact


def recall(limit=30):
    """Most recent facts first: [(filename, date, fact)]."""
    if not os.path.isdir(MEMORY_DIR):
        return []
    out = []
    for name in sorted(os.listdir(MEMORY_DIR), reverse=True):
        if not name.endswith(".md"):
            continue
        with open(os.path.join(MEMORY_DIR, name), encoding="utf-8") as fh:
            text = fh.read()
        body = re.sub(r"\A---.*?---\s*", "", text, flags=re.S).strip()
        out.append((name, name[:10], body))
        if len(out) >= limit:
            break
    return out
