/*
 * JARVIS front end — step 2: the graph, inspector, filters, hubs and search.
 * Conversation (step 3) and voice (step 4) plug into the same ask bar and
 * reactor; until they exist the UI says so plainly instead of pretending.
 */
(function () {
  "use strict";
  const TOKEN = document.querySelector('meta[name="jarvis-token"]').content;
  const $ = (id) => document.getElementById(id);
  const EXAMPLES = [
    "which short did best this month?",
    "where are we with Tandem Fitness?",
    "check my inbox",
    "plan my day",
    "what's my worst movie breakdown this month?",
    "how much do Shorts pay per thousand views?",
    "remember that my upload slot is 7pm",
    "brief me",
  ];

  let G = null, graphData = null, status = null;

  async function api(path, body) {
    const opts = { headers: { "X-Jarvis-Token": TOKEN } };
    if (body !== undefined) {
      opts.method = "POST";
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(path, opts);
    if (!res.ok) throw new Error(`${path} → HTTP ${res.status}`);
    return res.json();
  }

  // Degrade loudly: every failure lands on screen, not just in the console.
  function banner(msg, level) {
    const b = $("banner");
    if (!msg) { b.hidden = true; return; }
    b.textContent = msg; b.className = "banner" + (level === "warn" ? " warn" : ""); b.hidden = false;
  }
  function setState(state, detail) {
    $("reactor").dataset.state = state;
    $("state").textContent = state.toUpperCase();
    $("state-detail").textContent = detail || "";
  }
  const fmt = (n) => n.toLocaleString("en-GB");
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const swatch = (type) => { const s = el("span", "sw"); s.style.background = G.colorOf(type); s.style.boxShadow = `0 0 6px ${G.colorOf(type)}`; return s; };

  // ── clock ──
  function clock() {
    const d = new Date();
    $("clock").textContent = d.toLocaleTimeString("en-GB", { hour12: false });
    $("date").textContent = d.toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short", year: "numeric" }).toUpperCase();
  }

  // ── count-up for the big number ──
  function countUp(elm, to) {
    const t0 = performance.now();
    const step = (now) => {
      const u = Math.min(1, (now - t0) / 1400), e = 1 - Math.pow(1 - u, 3);
      elm.textContent = fmt(Math.round(to * e));
      if (u < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  // ── reactor bars (driven by the real mic level in step 4) ──
  function buildBars() {
    const bars = $("bars");
    for (let i = 0; i < 48; i++) {
      const b = el("i");
      b.style.setProperty("--rot", `${(i / 48) * 360}deg`);
      bars.appendChild(b);
    }
  }

  // ── system panel ──
  function renderStatus() {
    $("s-notes").textContent = fmt(status.notes);
    $("s-links").textContent = fmt(status.links);
    $("s-types").textContent = Object.keys(graphData.types).length;
    $("s-ms").textContent = status.built_ms + " ms";
    $("mode").textContent = status.demo ? "DEMO" : "LIVE DATA";
    $("mode").classList.toggle("real", !status.demo);
    $("count-label").textContent = status.demo ? "NOTES INDEXED · DEMO" : "NOTES INDEXED · YOUR FOLDERS";
    const h = $("health"); h.innerHTML = "";
    const row = (cls, label, detail) => { const li = el("li", cls); li.append(el("span", "dot")); const s = el("span"); s.append(el("b", null, label + " "), document.createTextNode(detail)); li.append(s); h.append(li); };
    row("ok", "memory", status.source);
    if (status.model.available) row("ok", "model", `${status.model.name} · ${status.model.via}`);
    else {
      row("bad", "model", "MISSING — " + status.model.detail);
      banner("Model missing: " + status.model.detail + " JARVIS is on keyword routing until it's fixed.", "warn");
    }
    if (status.voice.ok) row("ok", "voice", status.voice.detail);
    else {
      row("bad", "voice", "OFF — " + status.voice.detail);
      banner("Voice is off: " + status.voice.detail + " Typing still works.", "warn");
    }
    if (!status.demo && status.notes === 0) banner("Real mode, but nothing was indexed. Check JARVIS_FOLDERS in .env.", "warn");
  }

  // ── top hubs ──
  function renderHubs() {
    const ol = $("hubs"); ol.innerHTML = "";
    for (const id of graphData.hubs.slice(0, 10)) {
      const li = el("li");
      li.append(swatch(G.type[id]), el("span", "t", G.title[id]), el("span", "n", G.deg[id]));
      li.onclick = () => G.focus(id, { fly: true });
      ol.append(li);
    }
  }

  // ── filters with live counts ──
  let hidden = new Set();
  let hits = null;               // type -> count of current search hits
  function renderFilters() {
    const ul = $("filters"); ul.innerHTML = "";
    const types = Object.entries(graphData.types).sort((a, b) => b[1] - a[1]);
    const max = types[0] ? types[0][1] : 1;
    for (const [t, c] of types) {
      const li = el("li", hidden.has(t) ? "off" : "");
      li.style.color = G.colorOf(t);
      const wrap = el("span", "barwrap"), bar = el("div", "bar"); bar.style.width = Math.max(4, (c / max) * 100) + "%"; wrap.append(bar);
      const name = el("span", "t", t); name.style.color = "var(--text)";
      li.append(swatch(t), name, wrap);
      if (hits) li.append(el("span", "hit", hits[t] ? hits[t] : "·"));
      li.append(el("span", "n", fmt(c)));
      li.onclick = () => { hidden.has(t) ? hidden.delete(t) : hidden.add(t); G.setHiddenTypes(hidden); renderFilters(); };
      ul.append(li);
    }
  }

  // ── inspector ──
  let inspectSeq = 0;
  async function inspect(id) {
    const seq = ++inspectSeq;
    if (id < 0) { $("insp").hidden = true; $("insp-empty").hidden = false; return; }
    let n;
    try { n = await api(`/api/note?id=${id}`); } catch (e) { banner("Could not read that note: " + e.message); return; }
    if (seq !== inspectSeq) return;
    $("insp-empty").hidden = true; $("insp").hidden = false;
    const chip = $("insp-type"); chip.textContent = n.type; chip.style.color = G.colorOf(n.type);
    $("insp-deg").textContent = `${n.deg} links`;
    $("insp-title").textContent = n.title;
    $("insp-path").textContent = `${n.root}/${n.rel}` + (n.date ? ` · ${n.date}` : "");
    // Body as text; [[wikilinks]] become clickable spans (built with DOM, never innerHTML).
    const body = $("insp-body"); body.innerHTML = "";
    const text = n.body.replace(/^#\s+.*\n+/, "") + (n.truncated ? "\n…(truncated)" : "");
    const re = /\[\[([^\]|#\n]+)(?:#[^\]|\n]*)?(?:\|([^\]\n]*))?\]\]/g;
    let last = 0, m;
    while ((m = re.exec(text))) {
      body.append(document.createTextNode(text.slice(last, m.index)));
      const target = m[1].trim(), tid = titleIndex.get(target.toLowerCase());
      const s = el("span", "wl" + (tid == null ? " dead" : ""), m[2] || target);
      if (tid != null) s.onclick = () => G.focus(tid, { fly: true });
      body.append(s);
      last = re.lastIndex;
    }
    body.append(document.createTextNode(text.slice(last)));
    const ul = $("insp-links"); ul.innerHTML = "";
    for (const [j, title, type, deg] of n.neighbours) {
      const li = el("li");
      li.append(swatch(type), el("span", "t", title), el("span", "n", deg));
      li.onclick = (e) => {
        if (e.shiftKey) { G.setPath(G.shortestPath(id, j)); return; }
        G.focus(j, { fly: true });
      };
      ul.append(li);
    }
  }

  // ── path panel ──
  function renderPath(p) {
    $("path-box").hidden = p.length < 2;
    const ol = $("path"); ol.innerHTML = "";
    if (p.length < 2) return;
    for (const id of p) {
      const li = el("li");
      li.append(swatch(G.type[id]), el("span", "t", G.title[id]));
      li.onclick = () => G.flyTo(id);
      ol.append(li);
    }
  }

  // ── ask bar: conversation ──
  function rotatePlaceholder() {
    let i = 0;
    const q = $("q");
    const set = () => { q.placeholder = `ask JARVIS — try "${EXAMPLES[i++ % EXAMPLES.length]}"`; };
    set(); setInterval(set, 4200);
  }
  let busy = false;
  async function ask(text, tool) {
    text = (text || "").trim();
    if ((!text && !tool) || busy) return;
    busy = true;
    $("q").value = "";
    $("results").hidden = false; document.body.classList.add("has-results");
    $("results-head").textContent = "CONVERSATION";
    $("you").textContent = text || tool.replace("_", " ");
    const say = $("say"); say.textContent = "thinking…"; say.className = "say pending";
    $("badge-line").hidden = true; $("card-title").hidden = true; $("card-note").hidden = true;
    $("results-list").innerHTML = "";
    setState("thinking", tool ? tool.replace("_", " ") : "deciding");
    document.dispatchEvent(new CustomEvent("jarvis:thinking"));          // mic goes deaf while thinking
    let r;
    try { r = await api("/api/ask", tool ? { text, tool } : { text }); }
    catch (e) {
      busy = false;
      say.textContent = "I couldn't reach my own server. Is the window running agent/main.py still open?";
      setState("error", "server unreachable"); banner("Ask failed: " + e.message);
      document.dispatchEvent(new CustomEvent("jarvis:reply", { detail: { say: "" } }));   // releases the mic
      return;
    }
    busy = false;
    setState("idle", `${(r.ms / 1000).toFixed(1)} s · ${r.mode === "model" ? r.model : "no model"}`);
    say.className = "say"; say.textContent = r.say;
    const bl = $("badge-line");
    if (r.badge) { bl.textContent = r.badge; bl.className = "badge-line"; bl.hidden = false; }
    else if (r.mode === "model") { bl.textContent = `MODEL · ${r.model}${r.tool ? " · " + r.tool : ""}`; bl.className = "badge-line ok"; bl.hidden = false; }
    renderCard(r.card);
    document.dispatchEvent(new CustomEvent("jarvis:reply", { detail: r }));   // voice hooks in here (step 4)
  }
  function renderCard(card) {
    const ol = $("results-list"); ol.innerHTML = "";
    hits = null;
    if (!card) { G.setHighlight(null); renderFilters(); return; }
    $("card-title").textContent = card.title; $("card-title").hidden = false;
    if (card.note) { $("card-note").textContent = card.note; $("card-note").hidden = false; }
    hits = {};
    const ids = [];
    for (const x of card.rows || []) {
      const li = el("li", (x.tag === "suspicious" ? "suspicious" : "") + (x.node == null ? " nonode" : "")), row = el("div", "row");
      const t = x.node != null ? G.type[x.node] : null;
      if (t) { hits[t] = (hits[t] || 0) + 1; ids.push(x.node); }
      row.append(t ? swatch(t) : el("span", "sw"), el("span", "t", x.title), el("span", "n", x.tag || ""));
      li.append(row);
      if (x.meta) li.append(el("div", "meta", x.meta));
      if (x.sub) li.append(el("div", "snip", x.sub));
      if (x.node != null) li.onclick = () => G.focus(x.node, { fly: true });
      ol.append(li);
    }
    G.viewOffsetY = Math.min(260, window.innerHeight * 0.22);
    G.setHighlight(ids);
    renderFilters();
    if (ids.length) G.focus(ids[0], { fly: true });
  }
  async function showMemory() {
    let r;
    try { r = await api("/api/memory"); } catch (e) { banner("Memory failed: " + e.message); return; }
    $("results").hidden = false; document.body.classList.add("has-results");
    $("results-head").textContent = "MEMORY";
    $("you").textContent = "what do you remember about me?";
    const say = $("say"); say.className = "say";
    say.textContent = r.count ? `${r.count} thing${r.count === 1 ? "" : "s"} remembered. Newest first.`
                              : "Nothing yet. Say \"remember …\" and I'll write it down here.";
    $("badge-line").hidden = true; $("card-title").hidden = true; $("card-note").hidden = true;
    renderCard(r.card);
  }
  function closeResults() {
    $("results").hidden = true; document.body.classList.remove("has-results");
    G.viewOffsetY = 0; hits = null; G.setHighlight(null); renderFilters();
  }

  let titleIndex = new Map();

  async function boot() {
    clock(); setInterval(clock, 1000);
    buildBars();
    rotatePlaceholder();
    setState("idle", "loading memory");
    try {
      [status, graphData] = await Promise.all([api("/api/status"), api("/api/graph")]);
    } catch (e) {
      setState("error", "server unreachable");
      banner("Can't reach the JARVIS server (" + e.message + "). Is agent/main.py still running?");
      return;
    }
    $("who").textContent = "GUTS";
    G = new window.JarvisGraph($("graph"), graphData, {
      onFocus: (id) => inspect(id),
      onPath: (p) => renderPath(p),
    });
    window.__jarvis = { G };          // handy in devtools
    const reserve = () => {            // labels never draw over the counter
      const c = document.querySelector(".centre-count").getBoundingClientRect();
      G.reserved = [[c.left - 20, c.top - 6, c.right + 20, c.bottom + 4], [0, 0, window.innerWidth, 78]];
    };
    reserve(); window.addEventListener("resize", reserve);
    for (const [id, title] of graphData.nodes) if (!titleIndex.has(title.toLowerCase())) titleIndex.set(title.toLowerCase(), id);
    renderStatus(); renderHubs(); renderFilters();
    window.JarvisApp = { ask, setState, banner, status: () => status };
    if (window.JarvisVoice) window.JarvisVoice.init(status);
    countUp($("count"), status.notes);
    setState("idle", "standing by");

    $("ask").addEventListener("submit", (e) => { e.preventDefault(); ask($("q").value); });
    $("results-close").onclick = closeResults;
    $("results-new").onclick = async () => { await api("/api/reset", {}); closeResults(); };
    $("b-brief").onclick = () => ask("", "brief_me");
    $("b-plan").onclick = () => ask("", "plan_day");
    $("b-memory").onclick = showMemory;
    $("nav-memory").onclick = showMemory;
    $("path-clear").onclick = () => G.setPath([]);
    $("f-all").onclick = () => { hidden.clear(); G.setHiddenTypes(hidden); renderFilters(); };
    $("f-none").onclick = () => { hidden = new Set(Object.keys(graphData.types)); G.setHiddenTypes(hidden); renderFilters(); };
    window.addEventListener("keydown", (e) => {
      if (e.key === "/" && document.activeElement !== $("q")) { e.preventDefault(); $("q").focus(); }
      if (e.key === "Escape") { $("q").blur(); closeResults(); G.clearFocus(); }
    });
  }

  boot();
})();
