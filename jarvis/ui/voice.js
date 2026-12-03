/*
 * Voice: press MIC once, then just talk. ElevenLabs both ways, via our server.
 *
 * Turn-taking watches the real mic level with a Web Audio AnalyserNode. When you
 * go quiet for SILENCE_MS after speaking, the clip is sent to /api/listen
 * (ElevenLabs Scribe, server-side), the transcript goes to JARVIS, and the reply
 * comes back as mp3 from /api/speak.
 *
 * Three things that break voice loops, handled on purpose:
 *  - The mic goes DEAF while JARVIS thinks and speaks, or it transcribes its own
 *    voice through the speakers and talks to itself forever. Barge-in is an
 *    explicit action: MIC button, Space, or Esc.
 *  - The level loop runs on setInterval, NOT requestAnimationFrame: RAF stops
 *    dead in a background tab and the mic would go silently deaf.
 *  - Every failure is said on screen. A blocked mic that shows no error is the
 *    most confusing failure in this whole build.
 *
 * No browser Web Speech API: recording is MediaRecorder, transcription is server-side.
 */
(function () {
  "use strict";

  // ── tune here ────────────────────────────────────────────────────
  const SILENCE_MS = 900;          // quiet this long after you speak = end of turn, send it
  const MIN_SPEECH_MS = 350;       // shorter than this is a cough, not a sentence
  const MAX_SPEECH_MS = 30000;     // hard cap on one turn
  const IDLE_RECYCLE_MS = 8000;    // restart the recorder after this much silence (never upload long silence)
  const LEVEL_POLL_MS = 50;        // setInterval period for the level loop
  const CALIBRATE_MS = 700;        // listen to the room first; threshold sits above its noise floor
  const TAIL_MS = 350;             // stay deaf this long after JARVIS stops talking (room echo)
  const DEAD_MIC_MS = 5000;        // a mic that reads pure zero this long is broken or muted — say so
  // ─────────────────────────────────────────────────────────────────

  const TOKEN = document.querySelector('meta[name="jarvis-token"]').content;
  const $ = (id) => document.getElementById(id);

  const V = {
    on: false, stream: null, ctx: null, analyser: null, outAnalyser: null, timer: null,
    recorder: null, mime: "", recStart: 0,
    floor: 0, threshold: 0.02, speechStart: 0, lastVoice: 0, deafUntil: 0,
    busy: false, speaking: false, audio: null, endSpeech: null, cancelled: false,
    muted: false, liveSince: 0, maxLevel: 0, deadWarned: false, ok: false,
  };
  try { V.muted = localStorage.getItem("jarvis.muted") === "1"; } catch (e) { /* private mode */ }

  const app = () => window.JarvisApp;
  const state = (s, d) => app() && app().setState(s, d);
  const banner = (m, l) => app() && app().banner(m, l);
  function caption(text, cls) {
    const c = $("caption");
    c.textContent = text || "";
    c.className = "caption" + (cls ? " " + cls : "");
    c.hidden = !text;
  }

  // ── audio graph ──
  function ctx() {
    if (!V.ctx) V.ctx = new (window.AudioContext || window.webkitAudioContext)();
    if (V.ctx.state === "suspended") V.ctx.resume();
    return V.ctx;
  }
  function rms(analyser) {
    const buf = new Float32Array(analyser.fftSize);
    analyser.getFloatTimeDomainData(buf);
    let s = 0;
    for (let i = 0; i < buf.length; i++) s += buf[i] * buf[i];
    return Math.sqrt(s / buf.length);
  }

  // Reactor bars follow whichever is live: JARVIS's voice while speaking, your mic otherwise.
  let bars = null, freq = null;
  function drawBars(analyser) {
    if (!bars) bars = Array.from(document.querySelectorAll("#bars i"));
    if (!analyser) { for (const b of bars) { b.style.setProperty("--lv", 0); } return; }
    if (!freq || freq.length !== analyser.frequencyBinCount) freq = new Uint8Array(analyser.frequencyBinCount);
    analyser.getByteFrequencyData(freq);
    const n = bars.length, usable = Math.floor(freq.length * 0.55);
    for (let i = 0; i < n; i++) {
      // mirror around the ring so it reads as one shape
      const k = i < n / 2 ? i : n - 1 - i;
      const idx = Math.min(usable - 1, Math.floor(Math.pow(k / (n / 2), 1.6) * usable));
      bars[i].style.setProperty("--lv", (freq[idx] / 255).toFixed(3));
    }
  }

  // ── recording ──
  function pickMime() {
    for (const m of ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/webm", "audio/mp4"]) {
      if (window.MediaRecorder && MediaRecorder.isTypeSupported(m)) return m;
    }
    return "";
  }
  function startRecorder() {
    stopRecorder(true);
    try {
      V.recorder = new MediaRecorder(V.stream, V.mime ? { mimeType: V.mime } : undefined);
    } catch (e) {
      fail("This browser can't record audio (MediaRecorder failed: " + e.message + ").");
      return;
    }
    // Each recorder gets its own chunk list. A stopped recorder flushes one last chunk
    // asynchronously; with a shared list that orphan fragment led the next clip and
    // ElevenLabs rejected it as "file is corrupted".
    const chunks = [];
    V.recorder.chunks = chunks;
    V.recorder.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
    V.recorder.start(250);
    V.recStart = performance.now();
  }
  function stopRecorder(discard) {
    const r = V.recorder;
    V.recorder = null;
    if (!r || r.state === "inactive") return Promise.resolve(null);
    return new Promise((resolve) => {
      r.onstop = () => resolve(discard ? null : new Blob(r.chunks, { type: (V.mime || "audio/webm").split(";")[0] }));
      try { r.stop(); } catch (e) { resolve(null); }
    });
  }

  // ── the loop ──
  function tick() {
    if (!V.on) return;
    const now = performance.now();
    const level = rms(V.analyser);
    V.maxLevel = Math.max(V.maxLevel, level);
    $("meter").style.setProperty("--lv", Math.min(1, level / Math.max(V.threshold * 3, 0.03)).toFixed(3));
    drawBars(V.speaking ? V.outAnalyser : V.analyser);

    if (!V.deadWarned && now - V.liveSince > DEAD_MIC_MS && V.maxLevel < 0.0004) {
      V.deadWarned = true;
      banner("Your microphone is sending pure silence. Check it isn't muted, or pick the right input device in your system sound settings.", "warn");
      caption("mic sends silence — check the input device", "err");
    }

    const deaf = V.busy || V.speaking || now < V.deafUntil;
    if (deaf) {
      if (V.recorder) stopRecorder(true);           // nothing heard while deaf is ever kept
      V.speechStart = 0;
      return;
    }
    if (!V.recorder) { startRecorder(); caption("listening…"); state("listening", "say something"); }

    if (level > V.threshold) {
      if (!V.speechStart) V.speechStart = now;
      V.lastVoice = now;
      caption(`hearing you · ${((now - V.speechStart) / 1000).toFixed(1)} s`, "live");
    } else if (V.speechStart && now - V.lastVoice > SILENCE_MS) {
      const spoke = V.lastVoice - V.speechStart;
      if (spoke >= MIN_SPEECH_MS) endTurn();
      else { V.speechStart = 0; startRecorder(); caption("listening…"); }   // a cough
    } else if (!V.speechStart && now - V.recStart > IDLE_RECYCLE_MS) {
      startRecorder();
    }
    if (V.speechStart && now - V.speechStart > MAX_SPEECH_MS) endTurn();
  }

  async function endTurn() {
    V.busy = true;
    V.speechStart = 0;
    state("thinking", "transcribing");
    caption("transcribing…", "live");
    const blob = await stopRecorder(false);
    if (!blob || blob.size < 800) { V.busy = false; caption("didn't catch that — listening…"); return; }
    let text = "";
    try {
      const res = await fetch("/api/listen", {
        method: "POST", body: blob,
        headers: { "X-Jarvis-Token": TOKEN, "Content-Type": blob.type || "audio/webm" },
      });
      const out = await res.json();
      if (!res.ok) throw new Error(out.error || `HTTP ${res.status}`);
      text = out.text || "";
    } catch (e) {
      V.busy = false;
      banner("Couldn't transcribe: " + e.message, "warn");
      caption("transcription failed — see the banner", "err");
      return;
    }
    if (!text) { V.busy = false; caption("didn't catch that — listening…"); return; }
    caption(`“${text}”`, "heard");
    await app().ask(text);          // reply event → speak() takes over; deaf until it finishes
    V.busy = false;
  }

  // ── speaking ──
  async function speak(text) {
    if (V.muted || !V.ok || !text) return;
    V.speaking = true;
    V.cancelled = false;
    state("speaking", "Lily");
    let url = null;
    try {
      const res = await fetch("/api/speak", {
        method: "POST", headers: { "X-Jarvis-Token": TOKEN, "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      if (!res.ok) {
        let msg = `HTTP ${res.status}`;
        try { msg = (await res.json()).error || msg; } catch (e) { /* not json */ }
        throw new Error(msg);
      }
      const blob = await res.blob();
      if (V.cancelled) return;              // interrupted while the audio was still on its way
      url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      V.audio = audio;
      try {
        const src = ctx().createMediaElementSource(audio);
        V.outAnalyser = ctx().createAnalyser();
        V.outAnalyser.fftSize = 512;
        src.connect(V.outAnalyser); V.outAnalyser.connect(ctx().destination);
      } catch (e) { V.outAnalyser = null; }
      // Resolve on `ended`, not on play(): resolving early would reopen the mic over the tail of the reply.
      await new Promise((resolve) => {
        V.endSpeech = resolve;
        audio.addEventListener("ended", resolve, { once: true });
        audio.addEventListener("error", resolve, { once: true });
        audio.play().catch((e) => {
          banner("The browser blocked audio playback (" + e.name + "). Click anywhere on the page once, then ask again.", "warn");
          resolve();
        });
      });
    } catch (e) {
      banner("Voice out failed: " + e.message + " — reply shown as text only.", "warn");
    } finally {
      if (url) URL.revokeObjectURL(url);
      V.audio = null; V.endSpeech = null; V.speaking = false; V.outAnalyser = null;
      V.deafUntil = performance.now() + TAIL_MS;
      if (V.on) { caption("listening…"); state("listening", "say something"); }
      else { drawBars(null); state("idle", "standing by"); }
    }
  }
  function stopSpeaking() {
    if (!V.speaking) return false;
    V.cancelled = true;
    if (V.audio) { try { V.audio.pause(); } catch (e) { /* already gone */ } }
    if (V.endSpeech) V.endSpeech();
    V.deafUntil = 0;
    return true;
  }

  // ── live on / off ──
  function fail(msg) {
    stopLive(true);                       // stop first, then leave the error on screen
    banner(msg, "error");
    caption(msg, "err");
    state("error", "microphone problem");
  }
  async function startLive() {
    if (!V.ok) { banner("Voice is off: " + (app().status().voice.detail || "no key"), "warn"); return; }
    if (!window.isSecureContext) return fail("The microphone only works on http://127.0.0.1 or localhost — open JARVIS from that address.");
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return fail("This browser doesn't allow microphone access here.");
    if (!window.MediaRecorder) return fail("This browser can't record audio (no MediaRecorder).");
    let stream;
    caption("asking for the microphone…");
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch (e) {
      const why = {
        NotAllowedError: "Microphone blocked. Click the icon at the left of the address bar, set Microphone to Allow, then press MIC again.",
        SecurityError: "Microphone blocked by the browser's security settings.",
        NotFoundError: "No microphone found. Plug one in or enable it in your system sound settings.",
        NotReadableError: "The microphone is busy or failing — another app may be using it.",
        OverconstrainedError: "The microphone doesn't support the requested settings.",
        NotSupportedError: "The browser refused microphone access without asking. Allow the microphone for this site in the browser's site settings, then press MIC again.",
        AbortError: "The microphone failed to start. Close other apps using it and press MIC again.",
      }[e.name] || ("Microphone error: " + (e.message || e.name));
      return fail(why);
    }
    V.stream = stream;
    V.mime = pickMime();
    const track = stream.getAudioTracks()[0];
    track.onended = () => fail("The microphone disconnected.");
    track.onmute = () => banner("The microphone was muted by the system.", "warn");
    const src = ctx().createMediaStreamSource(stream);
    V.analyser = ctx().createAnalyser();
    V.analyser.fftSize = 1024;
    V.analyser.smoothingTimeConstant = 0.6;
    src.connect(V.analyser);                           // NOT to the speakers — no feedback loop

    // Calibrate against the room's own noise floor rather than a hardcoded threshold.
    caption("calibrating to the room — stay quiet a moment…");
    const samples = [];
    await new Promise((resolve) => {
      const t0 = performance.now();
      const id = setInterval(() => {
        samples.push(rms(V.analyser));
        drawBars(V.analyser);
        if (performance.now() - t0 > CALIBRATE_MS) { clearInterval(id); resolve(); }
      }, LEVEL_POLL_MS);
    });
    samples.sort((a, b) => a - b);
    V.floor = samples[Math.floor(samples.length / 2)] || 0;
    V.threshold = Math.min(0.08, Math.max(0.012, V.floor * 3));

    V.on = true; V.liveSince = performance.now(); V.maxLevel = 0; V.deadWarned = false;
    V.deafUntil = 0; V.speechStart = 0;
    $("b-mic").classList.add("on");
    $("b-mic").textContent = "LIVE";
    document.body.classList.add("live");
    V.timer = setInterval(tick, LEVEL_POLL_MS);
  }
  function stopLive(keepMessage) {
    V.on = false;
    clearInterval(V.timer); V.timer = null;
    stopRecorder(true);
    if (V.stream) V.stream.getTracks().forEach((t) => t.stop());
    V.stream = null; V.analyser = null;
    $("b-mic").classList.remove("on");
    $("b-mic").textContent = "MIC";
    document.body.classList.remove("live");
    $("meter").style.setProperty("--lv", 0);
    if (!V.speaking && !keepMessage) { drawBars(null); caption(""); state("idle", "standing by"); }
  }

  // ── controls ──
  function micPressed() {
    if (stopSpeaking()) { if (!V.on) startLive(); return; }      // barge-in
    V.on ? stopLive() : startLive();
  }
  function setMuted(m) {
    V.muted = m;
    try { localStorage.setItem("jarvis.muted", m ? "1" : "0"); } catch (e) { /* private mode */ }
    $("b-mute").classList.toggle("on", m);
    $("b-mute").textContent = m ? "MUTED" : "MUTE";
    if (m) stopSpeaking();
  }

  function init(status) {
    V.ok = !!(status.voice && status.voice.ok);
    const mic = $("b-mic"), mute = $("b-mute");
    mic.disabled = !V.ok; mute.disabled = !V.ok;
    mic.title = V.ok ? "Talk hands-free (Space). Press again to stop." : "Voice is off: " + status.voice.detail;
    mute.title = "Replies as text only";
    setMuted(V.muted);
    mic.onclick = micPressed;
    mute.onclick = () => setMuted(!V.muted);
    // Barge-in keys. Capture phase so Esc stops speech before anything else reacts to it.
    window.addEventListener("keydown", (e) => {
      const typing = document.activeElement && ["INPUT", "TEXTAREA"].includes(document.activeElement.tagName);
      if (e.key === "Escape" && stopSpeaking()) { e.stopImmediatePropagation(); e.preventDefault(); return; }
      if (e.code === "Space" && !typing && V.ok && !e.repeat) {
        e.preventDefault();
        if (document.activeElement && document.activeElement.tagName === "BUTTON") document.activeElement.blur();
        micPressed();
      }
    }, true);
    document.addEventListener("jarvis:thinking", () => { V.busy = true; });
    document.addEventListener("jarvis:reply", (e) => {
      const r = e.detail;
      speak(r.say).finally(() => { if (!V.speaking) V.busy = false; });
    });
  }

  window.JarvisVoice = { init, speak, stopSpeaking, startLive, stopLive, state: V };
})();
