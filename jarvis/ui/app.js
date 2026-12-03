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
    "what's the deal with Nimbus VPN?",
    "loop ending",
    "ideas still in the backlog",
    "copyright claim",
    "sponsorship disclosure",
    "what did I upload yesterday?",
    "hook in the first two seconds",
  ];

  let G = null, graphData = null, status = null;

  async function api(path) {
    const res = await fetch(path, { headers: { "X-Jarvis-Token": TOKEN } });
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
      b.style.transform = `rotate(${(i / 48) * 360}deg) translate(0, -72px)`;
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
    row("warn", "model", "not connected — " + status.model.detail);
    row(status.voice.configured ? "warn" : "bad", "voice", status.voice.configured ? "key found — " + status.voice.detail : "no ELEVENLABS_API_KEY in .env");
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

  // ── ask bar: step 2 = search only, and it says so ──
  function rotatePlaceholder() {
    let i = 0;
    const q = $("q");
    const set = () => { q.placeholder = `search your notes — try "${EXAMPLES[i++ % EXAMPLES.length]}"`; };
    set(); setInterval(set, 4200);
  }
  async function ask(query) {
    query = query.trim();
    if (!query) return;
    setState("thinking", "searching notes");
    let res;
    try { res = await api(`/api/search?q=${encodeURIComponent(query)}`); }
    catch (e) { setState("error", "search failed"); banner("Search failed: " + e.message); return; }
    const r = res.results;
    setState("idle", "standing by");
    $("results").hidden = false;
    $("results-head").textContent = r.length
      ? `KEYWORD SEARCH · ${r.length} NOTES · no model yet (step 3)`
      : `NOTHING IN YOUR NOTES MATCHES "${query.toUpperCase()}"`;
    const ol = $("results-list"); ol.innerHTML = "";
    hits = {};
    for (const x of r) {
      hits[x.type] = (hits[x.type] || 0) + 1;
      const li = el("li"), row = el("div", "row");
      row.append(swatch(x.type), el("span", "t", x.title), el("span", "n", x.type));
      li.append(row, el("div", "snip", x.snippet));
      li.onclick = () => G.focus(x.id, { fly: true });
      ol.append(li);
    }
    G.viewOffsetY = Math.min(260, window.innerHeight * 0.22);   // keep hits above the results box
    $("results").hidden = false; document.body.classList.add("has-results");
    G.setHighlight(r.map((x) => x.id));
    renderFilters();
    if (r.length) G.focus(r[0].id, { fly: true });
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
      G.reserved = [[c.left - 20, c.top - 6, c.right + 20, c.bottom + 4]];
    };
    reserve(); window.addEventListener("resize", reserve);
    for (const [id, title] of graphData.nodes) if (!titleIndex.has(title.toLowerCase())) titleIndex.set(title.toLowerCase(), id);
    renderStatus(); renderHubs(); renderFilters();
    countUp($("count"), status.notes);
    setState("idle", "standing by");

    $("ask").addEventListener("submit", (e) => { e.preventDefault(); ask($("q").value); });
    $("results-close").onclick = closeResults;
    $("path-clear").onclick = () => G.setPath([]);
    $("f-all").onclick = () => { hidden.clear(); G.setHiddenTypes(hidden); renderFilters(); };
    $("f-none").onclick = () => { hidden = new Set(Object.keys(graphData.types)); G.setHiddenTypes(hidden); renderFilters(); };
    document.querySelectorAll("[data-soon]").forEach((n) => (n.title = `arrives in build step ${n.dataset.soon}`));
    window.addEventListener("keydown", (e) => {
      if (e.key === "/" && document.activeElement !== $("q")) { e.preventDefault(); $("q").focus(); }
      if (e.key === "Escape") { $("q").blur(); closeResults(); G.clearFocus(); }
    });
  }

  boot();
})();
