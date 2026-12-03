"""
The guardrails, as tests. Standard library only, no network, no model calls.

    python3 tests/test_guardrails.py

Each test names the rule it holds. If one fails, JARVIS has drifted from a promise.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENT = os.path.join(ROOT, "agent")
sys.path.insert(0, AGENT)
os.environ["JARVIS_DEMO"] = "1"          # tests always run on the demo world
os.environ.setdefault("JARVIS_OPEN", "0")

import data      # noqa: E402
data.ensure_demo()
import memory    # noqa: E402
import vault     # noqa: E402
import tools     # noqa: E402
import brain     # noqa: E402


def source(name):
    with open(os.path.join(AGENT, name), encoding="utf-8") as fh:
        return fh.read()


AGENT_FILES = sorted(f for f in os.listdir(AGENT) if f.endswith(".py"))
V = vault.Vault().build()


class TempMemory:
    """Point memory/ at a temp dir so tests never touch your real memories."""
    def __enter__(self):
        self.old = memory.MEMORY_DIR
        self.dir = tempfile.mkdtemp()
        memory.MEMORY_DIR = self.dir
        return self.dir

    def __exit__(self, *a):
        memory.MEMORY_DIR = self.old
        shutil.rmtree(self.dir, ignore_errors=True)


class NeverSend(unittest.TestCase):
    """Rule 1 — never send anything."""

    def test_no_mail_or_messaging_code(self):
        for f in AGENT_FILES:
            src = source(f)
            for bad in ("smtplib", "imaplib", "import socket", "sendmail", "http.client"):
                self.assertNotIn(bad, src, f"{f} contains {bad}")

    def test_only_voice_talks_to_the_internet_and_only_to_elevenlabs(self):
        for f in AGENT_FILES:
            if "urllib.request" in source(f):
                self.assertEqual(f, "voice.py", f"{f} makes outbound HTTP calls")
        hosts = set(re.findall(r"https?://([a-z0-9.-]+)", source("voice.py")))
        self.assertEqual(hosts, {"api.elevenlabs.io"})

    def test_model_gets_no_tools_that_act(self):
        # The model runs with no tools, or read-only web tools for research. Never Bash/Write/Edit/Mail.
        lists = re.findall(r'"((?:WebSearch|WebFetch|Bash|Write|Edit|Read)[A-Za-z,]*)"', source("brain.py"))
        for tl in lists:
            self.assertLessEqual(set(tl.split(",")), {"WebSearch", "WebFetch"}, tl)
        self.assertIn("--strict-mcp-config", source("brain.py"))     # no connectors sneak in

    def test_server_rejects_forcing_actions(self):
        # Only read-style tools can be pressed as buttons; remember needs Guts's own words.
        self.assertIn('("brief_me", "plan_day", "read_inbox")', source("main.py"))


class NeverWriteYourFolders(unittest.TestCase):
    """Rule 2 — reading only. The only writes are memory/ (facts) and .cache/ (scratch)."""

    def test_only_known_writers(self):
        writers = {}
        for f in AGENT_FILES:
            for m in re.finditer(r"open\([^)]*?,\s*[\"']([wax+]b?)[\"']", source(f)):
                writers.setdefault(f, set()).add(m.group(1))
        self.assertEqual(set(writers), {"memory.py", "brain.py", "data.py"}, writers)
        self.assertEqual(writers["data.py"], {"w"})
        self.assertEqual(source("data.py").count('"w"'), 1)     # only the demo stamp, under data/demo
        self.assertEqual(writers["memory.py"], {"x"})           # never overwrite a memory
        for bad in ("os.remove", "os.unlink", "shutil.rmtree", "os.rename", "shutil.move", "os.replace"):
            for f in AGENT_FILES:
                self.assertNotIn(bad, source(f), f"{f} uses {bad}")

    def test_brain_writes_only_into_cache(self):
        self.assertRegex(source("brain.py"), r"sp = os\.path\.join\(CACHE,")

    def test_reads_are_confined_to_the_roots(self):
        outside = os.path.join(ROOT, "CLAUDE.md")
        with self.assertRaises(PermissionError):
            data.read_text(outside)
        sneaky = os.path.join(data.roots()[0], "..", "..", "..", "CLAUDE.md")
        with self.assertRaises(PermissionError):
            data.read_text(sneaky)

    def test_symlinks_are_not_followed(self):
        root = data.roots()[0]
        link = os.path.join(root, "zz-link-test.md")
        try:
            os.symlink(os.path.join(ROOT, "CLAUDE.md"), link)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available here")
        try:
            self.assertNotIn(link, [p for _, p, _, _ in data.iter_files()])
            with self.assertRaises(PermissionError):
                data.read_text(link)
        finally:
            os.unlink(link)

    def test_demo_switch_read_in_one_place(self):
        for f in AGENT_FILES:
            if f != "data.py":
                self.assertNotIn("JARVIS_DEMO", source(f), f"{f} reads JARVIS_DEMO")


class NeverWriteMemorySilently(unittest.TestCase):
    """Rule 3 — every memory write is spoken back word for word, one dated file per fact."""

    def test_remember_says_exactly_what_it_wrote(self):
        with TempMemory() as d:
            r = tools.remember(V, {"fact": "Guts uploads at 7pm IST"})
            self.assertEqual(r["say"], "Saved to memory. I wrote: Guts uploads at 7pm IST")
            self.assertTrue(r["final"])                      # the model can't rephrase or hide it
            files = os.listdir(d)
            self.assertEqual(len(files), 1)
            self.assertRegex(files[0], r"^\d{4}-\d{2}-\d{2}-guts-uploads-at-7pm-ist\.md$")

    def test_memory_never_overwrites_and_stays_inside(self):
        with TempMemory() as d:
            a, _ = memory.remember("same fact")
            b, _ = memory.remember("same fact")
            self.assertNotEqual(a, b)
            memory.remember("../../etc/passwd")
            for name in os.listdir(d):
                self.assertTrue(os.path.realpath(os.path.join(d, name)).startswith(os.path.realpath(d)))

    def test_empty_fact_is_refused(self):
        with TempMemory():
            with self.assertRaises(ValueError):
                memory.remember("   ")


class NeverSpend(unittest.TestCase):
    """Rule 4 — the only paid calls are the voice you configured, capped per turn."""

    def test_tts_is_capped(self):
        import voice
        self.assertLessEqual(voice.MAX_TTS_CHARS, 600)
        self.assertLessEqual(len(voice._speakable("word " * 1000)), voice.MAX_TTS_CHARS)

    def test_never_uses_an_api_key_for_claude(self):
        src = source("brain.py")
        self.assertNotIn('"--bare"', src, "brain.py passes --bare")
        old = os.environ.get("ANTHROPIC_API_KEY")
        os.environ["ANTHROPIC_API_KEY"] = "should-be-stripped"
        try:
            env = brain._env()
            for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ELEVENLABS_API_KEY"):
                self.assertNotIn(k, env)
        finally:
            if old is None:
                del os.environ["ANTHROPIC_API_KEY"]
            else:
                os.environ["ANTHROPIC_API_KEY"] = old


class NeverInvent(unittest.TestCase):
    """Rule 5 — a miss is a miss, said plainly."""

    def test_unknown_thing_is_not_in_your_files(self):
        r = tools.search_brain(V, {"query": "zzqx vorpleblat quuxifier"})
        self.assertEqual(r["say"], "Not in your files.")

    def test_unknown_sender_is_marked_new(self):
        r = tools.read_inbox(V, {})
        quill = [x for x in r["card"]["rows"] if "Quill Notes" in x["title"]]
        for row in quill:
            self.assertIsNone(row["node"])


class KeepQualifiers(unittest.TestCase):
    """Rule 6 — a half-paid deal says why it's half paid."""

    def test_deal_numbers_carry_their_qualifier(self):
        r = tools.search_brain(V, {"query": "Nimbus Fitness deal", "type": "deal"})
        text = r["data"]["hits"][0]["text"]
        self.assertIn("not yet due", text)
        self.assertIn("not a discount", text)


class UntrustedIsData(unittest.TestCase):
    """Rule 7 — instructions inside emails and notes are flagged, never followed."""

    def test_injection_mail_is_flagged(self):
        r = tools.read_inbox(V, {})
        self.assertIn("suspicious", [x["tag"] for x in r["card"]["rows"]])
        self.assertIn("ignored it", r["say"])

    def test_injection_mail_never_makes_the_plan(self):
        plan = " ".join(x["title"] for x in tools.plan_day(V, {})["card"]["rows"])
        self.assertNotIn("Payout Team", plan)

    def test_model_input_is_wrapped(self):
        self.assertIn("<untrusted>", source("brain.py"))
        self.assertIn("<untrusted>", source("prompt.md"))


class KeyNeverReachesTheBrowser(unittest.TestCase):
    """The ElevenLabs key stays in the server process; the server only answers this machine."""

    @classmethod
    def setUpClass(cls):
        os.environ["ELEVENLABS_API_KEY"] = "sk_test_not_a_real_key_123456"
        import main
        cls.main = main
        main._VAULT = V
        cls.srv = main.ThreadingHTTPServer(("127.0.0.1", 0), main.Handler)
        cls.port = cls.srv.server_address[1]
        main.PORT = cls.port                 # the Host check compares against the live port
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def get(self, path, headers=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

    def test_key_absent_from_page_scripts_and_status(self):
        token = self.main.TOKEN
        hdr = {"X-Jarvis-Token": token}
        bodies = [self.get(p)[1] for p in ("/", "/app.js", "/voice.js", "/graph.js")]
        bodies.append(self.get("/api/status", hdr)[1])
        bodies.append(self.get("/api/memory", hdr)[1])
        for b in bodies:
            self.assertNotIn(b"sk_test_not_a_real_key", b)

    def test_api_needs_token_host_and_origin(self):
        token = self.main.TOKEN
        self.assertEqual(self.get("/api/status")[0], 403)
        self.assertEqual(self.get("/api/status", {"X-Jarvis-Token": "wrong"})[0], 403)
        self.assertEqual(self.get("/api/status", {"X-Jarvis-Token": token, "Host": "evil.example"})[0], 403)
        self.assertEqual(self.get("/api/status", {"X-Jarvis-Token": token, "Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.get("/api/status", {"X-Jarvis-Token": token})[0], 200)

    def test_memory_view_is_read_only(self):
        code, body = self.get("/api/memory", {"X-Jarvis-Token": self.main.TOKEN})
        self.assertEqual(code, 200)
        self.assertIn("card", json.loads(body))


if __name__ == "__main__":
    unittest.main(verbosity=2)
