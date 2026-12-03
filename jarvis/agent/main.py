#!/usr/bin/env python3
"""
JARVIS server. Standard library only.

    python3 agent/main.py            # then open http://127.0.0.1:8730

Security, kept deliberately simple:
  * binds to 127.0.0.1 only — nothing on your network can reach it;
  * checks the Host header on every request (blocks DNS-rebinding pages);
  * every /api call needs a random token minted at launch and embedded in the
    page, and cross-origin requests are refused;
  * keys in .env stay in this process. The browser never sees them.
"""
import json
import os
import secrets
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import data   # noqa: E402
data.load_env()
import vault  # noqa: E402
import brain  # noqa: E402
import voice  # noqa: E402
import memory  # noqa: E402

ROOT = data.ROOT
UI_DIR = os.path.join(ROOT, "ui")
PORT = int(os.environ.get("JARVIS_PORT", "8730"))
TOKEN = secrets.token_urlsafe(24)
MAX_BODY = 64 * 1024
MAX_AUDIO = 8 * 1024 * 1024          # ~4 minutes of opus; a turn is a few seconds
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/graph.js": ("graph.js", "text/javascript; charset=utf-8"),
          "/voice.js": ("voice.js", "text/javascript; charset=utf-8"),
          "/styles.css": ("styles.css", "text/css; charset=utf-8")}

_VAULT = None
_VAULT_LOCK = threading.Lock()


def get_vault(rebuild=False):
    global _VAULT
    with _VAULT_LOCK:
        if _VAULT is None or rebuild:
            _VAULT = vault.Vault().build()
        return _VAULT


def _model():
    st = brain.model_status()
    return dict(available=st["ok"], detail=st["detail"], name=brain.MODEL or "Claude default",
                via="your Claude subscription (claude CLI)")


def _voice():
    st = voice.status()
    return dict(configured=st["configured"], ok=st["ok"], detail=st["detail"], voice=st.get("voice"),
                chars_left=st.get("chars_left"))


def status():
    v = get_vault()
    return dict(
        demo=data.demo_mode(), source=data.describe(),
        notes=len(v.nodes), links=len(v.edges()), built_ms=v.build_ms,
        model=_model(),
        voice=_voice(),
    )


def memory_card():
    """What JARVIS remembers about Guts, newest first. Read-only view of memory/."""
    facts = memory.recall(200)
    rows = [dict(title=f, meta=f"{d} · memory/{name}", sub="", tag="memory", node=None)
            for name, d, f in facts]
    return dict(count=len(facts), card=dict(
        kind="memory", title=f"Memory · {len(facts)} fact{'s' if len(facts) != 1 else ''}", rows=rows,
        note=("JARVIS only writes here when you say \"remember ...\", and reads back what it wrote. "
              "To forget something, delete its file in the jarvis/memory folder.")))


class Handler(BaseHTTPRequestHandler):
    server_version = "JARVIS"
    sys_version = ""

    def log_message(self, fmt, *args):      # quiet console; errors still surface
        pass

    # ── guards ──
    def _host_ok(self):
        return self.headers.get("Host", "") in {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}

    def _origin_ok(self):
        origin = self.headers.get("Origin")
        return origin is None or origin in {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}

    def _token_ok(self):
        return secrets.compare_digest(self.headers.get("X-Jarvis-Token", ""), TOKEN)

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _err(self, code, msg):
        self._send(code, {"error": msg})

    # ── routes ──
    def do_GET(self):
        if not self._host_ok():
            return self._err(403, "bad host")
        url = urllib.parse.urlparse(self.path)
        if url.path in STATIC:
            name, ctype = STATIC[url.path]
            with open(os.path.join(UI_DIR, name), "rb") as fh:
                body = fh.read()
            if name == "index.html":
                body = body.replace(b"__JARVIS_TOKEN__", TOKEN.encode())
            csp = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                   "img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; "
                   "frame-ancestors 'none'; base-uri 'none'")
            return self._send(200, body, ctype, {"Content-Security-Policy": csp})
        if not url.path.startswith("/api/"):
            return self._err(404, "not found")
        if not (self._origin_ok() and self._token_ok()):
            return self._err(403, "forbidden")
        q = urllib.parse.parse_qs(url.query)
        v = get_vault()
        if url.path == "/api/status":
            return self._send(200, status())
        if url.path == "/api/graph":
            g = v.graph_json()
            g["hubs"] = [n["id"] for n in v.hubs(12)]
            return self._send(200, g)
        if url.path == "/api/note":
            try:
                i = int(q.get("id", ["-1"])[0])
                n = v.nodes[i]
            except (ValueError, IndexError):
                return self._err(404, "no such note")
            body = v.body[i]
            return self._send(200, dict(
                id=i, title=n["title"], type=n["type"], rel=n["rel"], root=n["root"], date=n["date"],
                deg=n["deg"], body=body[:20000], truncated=len(body) > 20000,
                neighbours=sorted(([j, v.nodes[j]["title"], v.nodes[j]["type"], v.nodes[j]["deg"]]
                                   for j in v.adj[i]), key=lambda x: -x[3])[:60]))
        if url.path == "/api/memory":
            return self._send(200, memory_card())
        if url.path == "/api/search":
            query = (q.get("q", [""])[0])[:300]
            return self._send(200, dict(query=query, results=v.search(query, k=12)))
        return self._err(404, "not found")

    def do_POST(self):
        if not self._host_ok():
            return self._err(403, "bad host")
        if not (self._origin_ok() and self._token_ok()):
            return self._err(403, "forbidden")
        length = int(self.headers.get("Content-Length") or 0)
        if length > (MAX_AUDIO if self.path == "/api/listen" else MAX_BODY):
            return self._err(413, "too large")
        raw = self.rfile.read(length)
        if self.path == "/api/listen":
            # Raw audio from MediaRecorder -> ElevenLabs Scribe -> transcript. Key never leaves here.
            try:
                text = voice.transcribe(raw, self.headers.get("Content-Type", "audio/webm"))
            except voice.VoiceError as e:
                return self._send(502, {"error": str(e)})
            return self._send(200, {"text": text})
        if self.path == "/api/speak":
            try:
                text = str(json.loads(raw or b"{}").get("text") or "")
                audio = voice.speak(text)
            except (json.JSONDecodeError, AttributeError):
                return self._err(400, "bad json")
            except voice.VoiceError as e:
                return self._send(502, {"error": str(e)})
            return self._send(200, audio, "audio/mpeg")
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            return self._err(400, "bad json")
        if self.path == "/api/ask":
            text = str(body.get("text") or "")[:600]
            tool = body.get("tool")
            if tool is not None and tool not in ("brief_me", "plan_day", "read_inbox"):
                return self._err(400, "that tool can't be called directly")
            if not text.strip() and not tool:
                return self._err(400, "empty")
            return self._send(200, brain.turn(get_vault(), text, force_tool=tool))
        if self.path == "/api/reset":
            brain.reset()
            return self._send(200, {"ok": True})
        if self.path == "/api/reindex":
            v = get_vault(rebuild=True)
            return self._send(200, dict(notes=len(v.nodes), built_ms=v.build_ms))
        return self._err(404, "not found")


def main():
    t0 = time.time()
    v = get_vault()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}"
    print(f"JARVIS · {data.describe()} · {len(v.nodes):,} notes, {len(v.edges()):,} links "
          f"· ready in {int((time.time() - t0) * 1000)} ms")
    st = brain.model_status()
    print(("model · " + st["detail"] + f" · {brain.MODEL or 'default'} via your Claude subscription")
          if st["ok"] else ("model · MISSING — " + st["detail"] + " (keyword routing until fixed)"))
    vs = voice.status()
    print("voice · " + vs["detail"] if vs["ok"] else "voice · OFF — " + vs["detail"])
    threading.Thread(target=brain.prewarm, args=(v,), daemon=True).start()
    print(f"open {url}   (Ctrl+C to stop)")
    if os.environ.get("JARVIS_OPEN", "1") == "1":
        try:
            import webbrowser
            threading.Timer(0.4, lambda: webbrowser.open(url)).start()
        except Exception:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        brain.shutdown()


if __name__ == "__main__":
    main()
