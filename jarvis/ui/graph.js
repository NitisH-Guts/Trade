/*
 * Knowledge graph on a single <canvas>.
 *
 * Why canvas: SVG needs a DOM node per element and stalls past ~1,500 nodes.
 * Here every frame is one pass over typed arrays.
 *
 * Layout: force-directed. Repulsion uses a spatial grid with a distance cutoff,
 * so each node only looks at its 3x3 neighbourhood of cells — near-linear cost
 * instead of n². Links are springs; a weak pull keeps the cloud centred.
 *
 * Labels: most-connected first, and any label whose box collides with one
 * already placed is skipped, so the hub cluster never turns to mush.
 */
(function () {
  "use strict";

  const TYPE_COLORS = {
    short: "#ffcf5c", idea: "#efe2c2", script: "#e39b3c", note: "#a08452", review: "#c79a55",
    person: "#c4bcac", brand: "#e0735a", client: "#e0735a", deal: "#9cc47a", invoice: "#9cc47a",
    concept: "#6fc3b8", sop: "#7fa7d9", series: "#f08a4b", niche: "#e86f9a", channel: "#fff4d6",
    project: "#f08a4b", proposal: "#d6b36a", call: "#b7a37d", campaign: "#e86f9a",
    document: "#f5efe2", brief: "#d6b36a",
  };
  const FALLBACK = ["#d8b25e", "#b48ead", "#88c0d0", "#a3be8c", "#ebcb8b", "#d08770"];

  const CUT = 80;             // repulsion cutoff (world units) == grid cell size
  const CUT2 = CUT * CUT;
  const LINK_LEN = 22;
  const DECAY = 0.58;         // velocity decay
  const PULSE_EVERY = 2600;   // ms between idle pulses
  const PULSE_MS = 1500;

  function mulberry32(a) {
    return function () {
      a |= 0; a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function hexToRgb(h) {
    const n = parseInt(h.slice(1), 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }

  function makeSprite(hex) {
    const s = 64, c = document.createElement("canvas");
    c.width = c.height = s;
    const g = c.getContext("2d"), [r, gg, b] = hexToRgb(hex);
    const grad = g.createRadialGradient(s / 2, s / 2, 0, s / 2, s / 2, s / 2);
    grad.addColorStop(0, "rgba(255,250,235,1)");
    grad.addColorStop(0.12, `rgba(${r},${gg},${b},1)`);
    grad.addColorStop(0.32, `rgba(${r},${gg},${b},.35)`);
    grad.addColorStop(1, `rgba(${r},${gg},${b},0)`);
    g.fillStyle = grad;
    g.fillRect(0, 0, s, s);
    return c;
  }

  class Graph {
    constructor(canvas, data, cb) {
      this.cv = canvas;
      this.ctx = canvas.getContext("2d");
      this.cb = cb || {};
      const N = (this.N = data.nodes.length);
      this.title = new Array(N);
      this.type = new Array(N);
      this.deg = new Int32Array(N);
      this.x = new Float32Array(N); this.y = new Float32Array(N);
      this.vx = new Float32Array(N); this.vy = new Float32Array(N);
      this.px = new Float32Array(N); this.py = new Float32Array(N);   // drawn (breathing) positions
      this.r = new Float32Array(N);
      this.phase = new Float32Array(N);
      this.fixed = new Int8Array(N);
      this.hiddenNode = new Uint8Array(N);
      for (const [id, title, type, deg] of data.nodes) {
        this.title[id] = title; this.type[id] = type; this.deg[id] = deg;
        this.r[id] = 1.6 + Math.sqrt(deg) * 0.95;
      }
      const E = data.edges.length;
      this.ea = new Int32Array(E); this.eb = new Int32Array(E);
      this.adj = Array.from({ length: N }, () => []);
      data.edges.forEach(([a, b], i) => {
        this.ea[i] = a; this.eb[i] = b;
        this.adj[a].push(b); this.adj[b].push(a);
      });
      this.byDeg = Array.from({ length: N }, (_, i) => i).sort((a, b) => this.deg[b] - this.deg[a] || a - b);

      // Types and colours
      this.types = [...new Set(this.type)].sort();
      let fb = 0;
      this.colors = {};
      for (const t of this.types) this.colors[t] = TYPE_COLORS[t] || FALLBACK[fb++ % FALLBACK.length];
      this.sprites = {};
      for (const t of this.types) this.sprites[t] = makeSprite(this.colors[t]);
      this.hiddenTypes = new Set();

      // Deterministic start: phyllotaxis spiral, hubs in the middle.
      const rnd = mulberry32(7), GA = Math.PI * (3 - Math.sqrt(5));
      this.byDeg.forEach((id, k) => {
        const rad = 7 * Math.sqrt(k + 1);
        this.x[id] = Math.cos(k * GA) * rad + (rnd() - 0.5) * 4;
        this.y[id] = Math.sin(k * GA) * rad + (rnd() - 0.5) * 4;
        this.phase[id] = rnd() * Math.PI * 2;
      });

      this.alpha = 1; this.alphaTarget = 0;
      // Settle most of the way before the first frame; the rest animates in.
      for (let i = 0; i < 90; i++) this.tick();

      this.cam = { x: 0, y: 0, k: 1 };
      this.userMoved = false;
      this.hover = -1; this.focusId = -1;
      this.path = []; this.pathEdges = new Set();
      this.search = null;
      this.pulses = []; this.lastPulse = 0;
      this.labelFont = "10px ui-monospace, Menlo, Consolas, monospace";
      this._resize();
      this._fit(true);
      this._bind();
      this._loop = this._loop.bind(this);
      requestAnimationFrame(this._loop);
    }

    colorOf(t) { return this.colors[t] || FALLBACK[0]; }

    // ── simulation ──────────────────────────────────────────────
    tick() {
      const { N, x, y, vx, vy, deg, r } = this;
      const a = this.alpha;

      // Springs
      for (let i = 0; i < this.ea.length; i++) {
        const s = this.ea[i], t = this.eb[i];
        let dx = x[t] - x[s], dy = y[t] - y[s];
        let d = Math.sqrt(dx * dx + dy * dy) || 0.01;
        const L = LINK_LEN + r[s] + r[t];
        const k = ((d - L) / d) * a * (1 / Math.min(deg[s], deg[t])) * 0.9;
        const bs = deg[s] / (deg[s] + deg[t]);
        dx *= k; dy *= k;
        vx[t] -= dx * bs; vy[t] -= dy * bs;
        vx[s] += dx * (1 - bs); vy[s] += dy * (1 - bs);
      }

      // Repulsion on a spatial grid with a cutoff
      const cell = new Map();
      for (let i = 0; i < N; i++) {
        const key = (Math.floor(x[i] / CUT) + 2048) * 4096 + (Math.floor(y[i] / CUT) + 2048);
        let b = cell.get(key);
        if (!b) cell.set(key, (b = []));
        b.push(i);
      }
      for (let i = 0; i < N; i++) {
        const cx = Math.floor(x[i] / CUT) + 2048, cy = Math.floor(y[i] / CUT) + 2048;
        const qi = 30 + 6 * Math.sqrt(deg[i]);
        for (let ox = -1; ox <= 1; ox++) for (let oy = -1; oy <= 1; oy++) {
          const b = cell.get((cx + ox) * 4096 + (cy + oy));
          if (!b) continue;
          for (const j of b) {
            if (j <= i) continue;
            let dx = x[j] - x[i], dy = y[j] - y[i];
            let d2 = dx * dx + dy * dy;
            if (d2 > CUT2) continue;
            if (d2 < 1) { dx = (i % 7) - 3 + 0.5; dy = (j % 5) - 2 + 0.5; d2 = dx * dx + dy * dy; }
            const qj = 30 + 6 * Math.sqrt(deg[j]);
            let f = (-(qi + qj) * 0.5 * a) / d2;
            const minD = r[i] + r[j] + 2;
            if (d2 < minD * minD) f -= 0.5 * a;       // soft collision
            vx[i] += dx * f; vy[i] += dy * f;
            vx[j] -= dx * f; vy[j] -= dy * f;
          }
        }
      }

      // Centre, integrate
      for (let i = 0; i < N; i++) {
        vx[i] -= x[i] * 0.018 * a; vy[i] -= y[i] * 0.018 * a;
        if (this.fixed[i]) { vx[i] = vy[i] = 0; continue; }
        vx[i] *= DECAY; vy[i] *= DECAY;
        x[i] += vx[i]; y[i] += vy[i];
      }
      this.alpha += (this.alphaTarget - this.alpha) * 0.022;
    }

    // ── camera ──────────────────────────────────────────────────
    _resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.dpr = dpr;
      this.W = this.cv.clientWidth; this.H = this.cv.clientHeight;
      this.cv.width = Math.round(this.W * dpr); this.cv.height = Math.round(this.H * dpr);
    }
    _bounds() {
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (let i = 0; i < this.N; i++) {
        if (this.hiddenNode[i]) continue;
        x0 = Math.min(x0, this.x[i]); x1 = Math.max(x1, this.x[i]);
        y0 = Math.min(y0, this.y[i]); y1 = Math.max(y1, this.y[i]);
      }
      return isFinite(x0) ? [x0, y0, x1, y1] : [-100, -100, 100, 100];
    }
    _fit(snap) {
      const [x0, y0, x1, y1] = this._bounds();
      const w = Math.max(x1 - x0, 50), h = Math.max(y1 - y0, 50);
      const top = 84, bottom = 190;                 // header above, counter + ask bar below
      const k = Math.min((this.W * 0.56) / w, (this.H - top - bottom) / h);
      const tx = (x0 + x1) / 2;
      const ty = (y0 + y1) / 2 - ((top + this.H - bottom) / 2 - this.H / 2) / k;
      if (snap) { this.cam = { x: tx, y: ty, k }; return; }
      this.cam.x += (tx - this.cam.x) * 0.08; this.cam.y += (ty - this.cam.y) * 0.08;
      this.cam.k += (k - this.cam.k) * 0.08;
    }
    toWorld(sx, sy) {
      return [(sx - this.W / 2) / this.cam.k + this.cam.x, (sy - this.H / 2) / this.cam.k + this.cam.y];
    }
    flyTo(id, minK) {
      const k = Math.max(this.cam.k, minK || 1.8);
      // Park the node in the upper part of the screen when something covers the bottom.
      const dy = (this.viewOffsetY || 0) / k;
      this.fly = { x: this.x[id], y: this.y[id] + dy, k, t0: performance.now(), from: { ...this.cam } };
      this.userMoved = true;
    }

    // ── state from the app ──────────────────────────────────────
    focus(id, opts) {
      this.focusId = id;
      if (opts && opts.fly) this.flyTo(id);
      this.cb.onFocus && this.cb.onFocus(id);
    }
    clearFocus() {
      this.focusId = -1; this.path = []; this.pathEdges.clear();
      this.cb.onFocus && this.cb.onFocus(-1);
      this.cb.onPath && this.cb.onPath([]);
    }
    shortestPath(a, b) {
      if (a === b) return [a];
      const prev = new Int32Array(this.N).fill(-2);
      prev[a] = -1;
      const q = [a];
      for (let h = 0; h < q.length; h++) {
        const c = q[h];
        for (const n of this.adj[c]) {
          if (prev[n] !== -2) continue;
          prev[n] = c;
          if (n === b) {
            const p = [b];
            while (prev[p[p.length - 1]] !== -1) p.push(prev[p[p.length - 1]]);
            return p.reverse();
          }
          q.push(n);
        }
      }
      return [];
    }
    setPath(p) {
      this.path = p;
      this.pathEdges = new Set();
      for (let i = 1; i < p.length; i++) this.pathEdges.add(Math.min(p[i - 1], p[i]) + ":" + Math.max(p[i - 1], p[i]));
      this.cb.onPath && this.cb.onPath(p);
    }
    setHighlight(ids) { this.search = ids && ids.length ? new Set(ids) : null; }
    setHiddenTypes(set) {
      this.hiddenTypes = new Set(set);
      for (let i = 0; i < this.N; i++) this.hiddenNode[i] = this.hiddenTypes.has(this.type[i]) ? 1 : 0;
      if (!this.userMoved) this._fit(false);
    }
    reheat(v) { this.alpha = Math.max(this.alpha, v || 0.3); }

    // ── input ───────────────────────────────────────────────────
    _pick(sx, sy) {
      const [wx, wy] = this.toWorld(sx, sy);
      let best = -1, bd = Infinity;
      const slop = 6 / this.cam.k;
      for (let i = 0; i < this.N; i++) {
        if (this.hiddenNode[i]) continue;
        const dx = this.px[i] - wx, dy = this.py[i] - wy;
        const d = dx * dx + dy * dy, rr = Math.max(this.r[i], slop) + slop * 0.5;
        if (d < rr * rr && d < bd) { bd = d; best = i; }
      }
      return best;
    }
    _bind() {
      const cv = this.cv;
      let down = null;
      window.addEventListener("resize", () => { this._resize(); });
      cv.addEventListener("pointerdown", (e) => {
        cv.setPointerCapture(e.pointerId);
        const id = this._pick(e.offsetX, e.offsetY);
        down = { x: e.offsetX, y: e.offsetY, id, moved: false, cam: { ...this.cam } };
        if (id >= 0) { this.fixed[id] = 1; }
        cv.classList.add("dragging");
      });
      cv.addEventListener("pointermove", (e) => {
        if (down) {
          const dx = e.offsetX - down.x, dy = e.offsetY - down.y;
          if (Math.abs(dx) + Math.abs(dy) > 4) down.moved = true;
          if (!down.moved) return;
          this.userMoved = true; this.fly = null;
          if (down.id >= 0) {
            const [wx, wy] = this.toWorld(e.offsetX, e.offsetY);
            this.x[down.id] = wx; this.y[down.id] = wy;
            this.alphaTarget = 0.08; this.reheat(0.12);
          } else {
            this.cam.x = down.cam.x - dx / this.cam.k;
            this.cam.y = down.cam.y - dy / this.cam.k;
          }
          return;
        }
        const id = this._pick(e.offsetX, e.offsetY);
        if (id !== this.hover) {
          this.hover = id;
          cv.classList.toggle("pointer", id >= 0);
          this.cb.onHover && this.cb.onHover(id);
        }
      });
      const up = (e) => {
        if (!down) return;
        cv.classList.remove("dragging");
        if (down.id >= 0) { this.fixed[down.id] = 0; this.alphaTarget = 0; }
        if (!down.moved) {
          const id = down.id;
          if (id >= 0 && e.shiftKey && this.focusId >= 0 && id !== this.focusId) {
            this.setPath(this.shortestPath(this.focusId, id));
          } else if (id >= 0) {
            this.setPath([]);
            this.focus(id);
          } else {
            this.clearFocus();
          }
        }
        down = null;
      };
      cv.addEventListener("pointerup", up);
      cv.addEventListener("pointercancel", up);
      cv.addEventListener("pointerleave", () => { if (!down && this.hover >= 0) { this.hover = -1; this.cb.onHover && this.cb.onHover(-1); } });
      cv.addEventListener("wheel", (e) => {
        e.preventDefault();
        this.userMoved = true; this.fly = null;
        const [wx, wy] = this.toWorld(e.offsetX, e.offsetY);
        const k = Math.min(14, Math.max(0.05, this.cam.k * Math.exp(-e.deltaY * 0.0015)));
        this.cam.k = k;
        this.cam.x = wx - (e.offsetX - this.W / 2) / k;
        this.cam.y = wy - (e.offsetY - this.H / 2) / k;
      }, { passive: false });
    }

    // ── render ──────────────────────────────────────────────────
    _loop(now) {
      if (this.alpha > 0.004 || this.alphaTarget > 0) this.tick();
      if (!this.userMoved && this.alpha > 0.01) this._fit(false);
      if (this.fly) {
        const f = this.fly, t = Math.min(1, (now - f.t0) / 650), e = 1 - Math.pow(1 - t, 3);
        this.cam.x = f.from.x + (f.x - f.from.x) * e;
        this.cam.y = f.from.y + (f.y - f.from.y) * e;
        this.cam.k = f.from.k + (f.k - f.from.k) * e;
        if (t >= 1) this.fly = null;
      }
      this._draw(now);
      requestAnimationFrame(this._loop);
    }

    _lit() {
      // Which nodes are lit: hover wins; otherwise focus + path + search.
      const lit = new Set();
      let centre = -1;
      if (this.hover >= 0) centre = this.hover;
      else if (this.focusId >= 0) centre = this.focusId;
      if (centre >= 0) { lit.add(centre); for (const n of this.adj[centre]) lit.add(n); }
      for (const p of this.path) lit.add(p);
      if (this.search && this.hover < 0) for (const s of this.search) lit.add(s);
      return { lit, centre, any: lit.size > 0 };
    }

    _draw(now) {
      const { ctx, N, x, y, px, py, r, cam, dpr } = this;
      const W = this.W, H = this.H, k = cam.k;
      // Breathing: each node drifts on its own slow sine — the cloud never quite stops.
      const t = now * 0.00055;
      for (let i = 0; i < N; i++) {
        px[i] = x[i] + Math.sin(t + this.phase[i]) * 1.1;
        py[i] = y[i] + Math.cos(t * 0.9 + this.phase[i] * 1.3) * 1.1;
      }
      const sx = (i) => (px[i] - cam.x) * k + W / 2;
      const sy = (i) => (py[i] - cam.y) * k + H / 2;

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);
      const { lit, centre, any } = this._lit();

      // Edges
      ctx.lineWidth = 1;
      ctx.globalCompositeOperation = "source-over";
      ctx.strokeStyle = any ? "rgba(216,178,94,0.012)" : "rgba(216,178,94,0.075)";
      ctx.beginPath();
      const hiEdges = [];
      for (let e = 0; e < this.ea.length; e++) {
        const a = this.ea[e], b = this.eb[e];
        if (this.hiddenNode[a] || this.hiddenNode[b]) continue;
        const touches = centre >= 0 && (a === centre || b === centre);
        const searchEdge = this.search && this.hover < 0 && this.search.has(a) && this.search.has(b);
        if (touches || searchEdge) { hiEdges.push(e); continue; }
        ctx.moveTo(sx(a), sy(a)); ctx.lineTo(sx(b), sy(b));
      }
      ctx.stroke();
      if (hiEdges.length) {
        ctx.strokeStyle = "rgba(243,216,145,0.55)";
        ctx.beginPath();
        for (const e of hiEdges) { const a = this.ea[e], b = this.eb[e]; ctx.moveTo(sx(a), sy(a)); ctx.lineTo(sx(b), sy(b)); }
        ctx.stroke();
      }
      if (this.path.length > 1) {
        ctx.strokeStyle = "rgba(255,236,180,0.95)"; ctx.lineWidth = 2.2;
        ctx.shadowColor = "rgba(255,210,120,.8)"; ctx.shadowBlur = 10;
        ctx.beginPath();
        ctx.moveTo(sx(this.path[0]), sy(this.path[0]));
        for (let i = 1; i < this.path.length; i++) ctx.lineTo(sx(this.path[i]), sy(this.path[i]));
        ctx.stroke();
        ctx.shadowBlur = 0; ctx.lineWidth = 1;
      }

      // Nodes — additive sprites, the particle-cloud look
      ctx.globalCompositeOperation = "lighter";
      // With nothing lit, one pass at full strength. Otherwise: everything else at
      // ~10% first, then the lit set on top.
      for (let pass = any ? 0 : 1; pass < 2; pass++) {
        for (let i = 0; i < N; i++) {
          if (this.hiddenNode[i]) continue;
          const isLit = !any || lit.has(i);
          if ((pass === 1) !== isLit) continue;
          const X = sx(i), Y = sy(i);
          let rs = Math.max(0.9, r[i] * k);
          if (i === this.hover || i === this.focusId) rs *= 1.6;        // hover lifts
          const s = Math.min(rs * 4.2, rs * 1.6 + 26);   // glow stops growing when zoomed in
          if (X < -s || Y < -s || X > W + s || Y > H + s) continue;
          ctx.globalAlpha = any && !isLit ? 0.1 : 0.9;
          ctx.drawImage(this.sprites[this.type[i]], X - s / 2, Y - s / 2, s, s);
          if (rs > 5) {                                   // crisp body once it is big on screen
            ctx.fillStyle = this.colors[this.type[i]];
            ctx.globalAlpha *= 0.55;
            ctx.beginPath(); ctx.arc(X, Y, rs * 0.62, 0, Math.PI * 2); ctx.fill();
          }
        }
      }
      ctx.globalAlpha = 1;

      // Rings on focus and path ends
      ctx.globalCompositeOperation = "source-over";
      const ring = (i, col, w) => {
        ctx.strokeStyle = col; ctx.lineWidth = w;
        ctx.beginPath(); ctx.arc(sx(i), sy(i), Math.max(5, r[i] * k * 1.9) + 3, 0, Math.PI * 2); ctx.stroke();
      };
      if (this.focusId >= 0 && !this.hiddenNode[this.focusId]) ring(this.focusId, "rgba(243,216,145,.9)", 1.2);
      if (this.path.length > 1) ring(this.path[this.path.length - 1], "rgba(255,236,180,.9)", 1.2);

      // Idle pulse along a random link
      this._pulses(now, sx, sy, any);

      // Labels, collision-rejected
      this._labels(sx, sy, lit, any);
    }

    _pulses(now, sx, sy, any) {
      const ctx = this.ctx;
      if (!any && this.hover < 0 && now - this.lastPulse > PULSE_EVERY && this.ea.length) {
        this.lastPulse = now;
        for (let tries = 0; tries < 20; tries++) {
          const e = Math.floor(Math.random() * this.ea.length);
          if (this.hiddenNode[this.ea[e]] || this.hiddenNode[this.eb[e]]) continue;
          const rev = Math.random() < 0.5;
          this.pulses.push({ a: rev ? this.eb[e] : this.ea[e], b: rev ? this.ea[e] : this.eb[e], t0: now });
          break;
        }
      }
      ctx.globalCompositeOperation = "lighter";
      this.pulses = this.pulses.filter((p) => now - p.t0 < PULSE_MS);
      for (const p of this.pulses) {
        const u = (now - p.t0) / PULSE_MS;
        const ax = sx(p.a), ay = sy(p.a), bx = sx(p.b), by = sy(p.b);
        ctx.strokeStyle = `rgba(255,226,150,${0.35 * (1 - Math.abs(u - 0.5) * 2)})`;
        ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
        const X = ax + (bx - ax) * u, Y = ay + (by - ay) * u, s = 16;
        ctx.globalAlpha = 0.9;
        ctx.drawImage(this.sprites[this.type[p.b]] || this.sprites[this.types[0]], X - s / 2, Y - s / 2, s, s);
        ctx.globalAlpha = 1;
      }
      ctx.globalCompositeOperation = "source-over";
    }

    _labels(sx, sy, lit, any) {
      const ctx = this.ctx, k = this.cam.k, W = this.W, H = this.H;
      ctx.font = this.labelFont;
      ctx.textBaseline = "middle";
      const placed = (this.reserved || []).map((b) => b.slice());   // screen boxes owned by the UI
      const forced = [];
      if (this.hover >= 0) forced.push(this.hover);
      if (this.focusId >= 0) forced.push(this.focusId);
      forced.push(...this.path);
      if (any) for (const i of this.byDeg) if (lit.has(i) && forced.length < 80) forced.push(i);
      const seen = new Set();
      const tryLabel = (i, strong) => {
        if (seen.has(i) || this.hiddenNode[i]) return;
        seen.add(i);
        const X = sx(i), Y = sy(i);
        if (X < 0 || Y < 0 || X > W || Y > H) return;
        let text = this.title[i];
        if (text.length > 34) text = text.slice(0, 33) + "…";
        const w = ctx.measureText(text).width, off = Math.max(4, this.r[i] * k * 1.4) + 4;
        const box = [X + off - 2, Y - 7, X + off + w + 2, Y + 7];
        for (const b of placed) if (box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1]) return;
        placed.push(box);
        ctx.fillStyle = strong ? "rgba(255,240,205,.95)" : "rgba(222,205,170,.62)";
        ctx.fillText(text, X + off, Y);
      };
      for (const i of forced) tryLabel(i, true);
      if (placed.length > 60) return;
      let budget = 0;
      for (const i of this.byDeg) {
        if (any && !lit.has(i)) continue;
        const rs = this.r[i] * k;
        if (rs < 4.2 && budget >= 12) break;   // always offer the top hubs, then only big-on-screen nodes
        budget++;
        tryLabel(i, false);
        if (placed.length > 90) break;
      }
    }
  }

  window.JarvisGraph = Graph;
})();
