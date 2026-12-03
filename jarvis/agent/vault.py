"""
Folders -> searchable graph.

Every file is a node; every [[wikilink]] that resolves to another file is an
edge. Files come exclusively from data.py — this module never opens a path
itself. Search is BM25 over title + body, so it works with no model at all
(the no-LLM routing in step 3 leans on these scores).

    python3 agent/vault.py           # index and print counts by type + top hubs
"""
import collections
import math
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import data  # noqa: E402

_FM = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)
_WIKI = re.compile(r"\[\[([^\]\|#\n]+)(?:#[^\]\|\n]*)?(?:\|[^\]\n]*)?\]\]")
_H1 = re.compile(r"^#\s+(.+)$", re.M)
_WORD = re.compile(r"[a-z0-9£$€][a-z0-9'£$€.,-]*[a-z0-9]|[a-z0-9]")
RANK_WORDS = set("best worst top most least highest lowest biggest smallest performed performing "
                 "did do does done month week year today yesterday recent recently last this past ever "
                 "views viewed view watched short shorts video videos deal deals idea ideas "
                 "number numbers many much performance perform performed popular successful success "
                 "good bad well poorly strongest weakest highest stats stat".split())
STOP = set("the a an and or of to in on for with at by from is are was were be been it this "
           "that as but not no yes do does did have has had i you we they he she my our your "
           "me us what which who how when where why can could would should will just".split())

# Folder names -> type, for files with no `type:` frontmatter.
FOLDER_TYPES = {"clients": "client", "client": "client", "projects": "project", "calls": "call",
                "meetings": "call", "people": "person", "contacts": "person", "invoices": "invoice",
                "proposals": "proposal", "sops": "sop", "concepts": "concept", "campaigns": "campaign",
                "briefs": "brief", "daily": "note", "journal": "note"}


def tokens(text):
    return [t for t in _WORD.findall(text.lower()) if t not in STOP]


def _frontmatter(text):
    m = _FM.match(text)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith((" ", "-")):
            k, _, v = line.partition(":")
            meta[k.strip().lower()] = v.strip().strip('"').strip("'")
    return meta, text[m.end():]


class Vault:
    def __init__(self):
        self.nodes = []          # dicts: id,title,type,path,rel,deg,date
        self.by_key = {}         # lowercase title/stem -> id
        self.adj = []            # list of sets
        self.body = []           # plain text (for search + inspector)
        self.unresolved = 0
        self.built_at = 0
        self._df = {}
        self._tf = []
        self._len = []

    # ── build ──
    def build(self):
        t0 = time.time()
        data.ensure_demo()
        raw_links = []
        for root, path, rel, size in data.iter_files():
            try:
                text = data.read_text(path)
            except (OSError, PermissionError):
                continue
            meta, body = _frontmatter(text)
            stem = os.path.splitext(os.path.basename(path))[0]
            h1 = _H1.search(body)
            title = meta.get("title") or (h1.group(1).strip() if h1 else stem)
            ntype = (meta.get("type") or self._type_from_path(rel, path)).lower()
            nid = len(self.nodes)
            nums = {}
            for k, val in meta.items():
                try:
                    nums[k] = float(val) if "." in val else int(val)
                except ValueError:
                    pass
            self.nodes.append(dict(id=nid, title=title, type=ntype, rel=rel,
                                   root=os.path.basename(root), path=path,
                                   date=meta.get("date", ""), size=size,
                                   status=meta.get("status", ""), nums=nums))
            self.body.append(body)
            for key in {title.lower(), stem.lower()}:
                self.by_key.setdefault(key, nid)
            raw_links.append([m.group(1).strip() for m in _WIKI.finditer(body)])

        self.adj = [set() for _ in self.nodes]
        for src, targets in enumerate(raw_links):
            for t in targets:
                dst = self.by_key.get(t.lower())
                if dst is None:
                    self.unresolved += 1
                elif dst != src:
                    self.adj[src].add(dst); self.adj[dst].add(src)
        for n in self.nodes:
            n["deg"] = len(self.adj[n["id"]])
        self._index()
        self.built_at = time.time()
        self.build_ms = int((self.built_at - t0) * 1000)
        return self

    @staticmethod
    def _type_from_path(rel, path):
        if path.lower().endswith(".pdf"):
            return "document"
        for part in reversed(os.path.dirname(rel).split(os.sep)):
            if part.lower() in FOLDER_TYPES:
                return FOLDER_TYPES[part.lower()]
        return "note"

    # ── search (BM25) ──
    def _index(self):
        df = collections.Counter()
        self._tf, self._len = [], []
        for n, body in zip(self.nodes, self.body):
            toks = tokens(n["title"]) * 3 + tokens(body)     # title weighted 3x
            tf = collections.Counter(toks)
            self._tf.append(tf); self._len.append(len(toks))
            df.update(tf.keys())
        self._df = df
        self._avg = (sum(self._len) / len(self._len)) if self._len else 1

    def search(self, query, k=8):
        q = tokens(query)
        if not q:
            return []
        N, k1, b = len(self.nodes), 1.4, 0.75
        scores = collections.defaultdict(float)
        for term in set(q):
            df = self._df.get(term)
            if not df:
                continue
            idf = math.log(1 + (N - df + .5) / (df + .5))
            for i, tf in enumerate(self._tf):
                f = tf.get(term)
                if f:
                    scores[i] += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * self._len[i] / self._avg))
        # A little credit for being a hub: ties go to the better-connected note.
        ranked = sorted(scores.items(), key=lambda kv: (-(kv[1] + .02 * self.nodes[kv[0]]["deg"] ** .5), kv[0]))
        return [dict(id=i, score=round(s, 3), title=self.nodes[i]["title"], type=self.nodes[i]["type"],
                     rel=self.nodes[i]["rel"], snippet=self.snippet(i, q)) for i, s in ranked[:k]]

    def numeric_fields(self):
        """{type: sorted numeric frontmatter keys} — tells the model what it can sort by."""
        out = collections.defaultdict(set)
        for n in self.nodes:
            out[n["type"]].update(n["nums"])
        return {t: sorted(v) for t, v in out.items() if v}

    def query(self, text="", type=None, sort=None, desc=True, since=None, until=None,
              status=None, limit=8):
        """Structured lookup: filter by type/date/status, rank by a number or by text."""
        cand = range(len(self.nodes))
        if type:
            cand = [i for i in cand if self.nodes[i]["type"] == type]
        if since:
            cand = [i for i in cand if self.nodes[i]["date"] and self.nodes[i]["date"] >= since]
        if until:
            cand = [i for i in cand if self.nodes[i]["date"] and self.nodes[i]["date"] <= until]
        if status:
            cand = [i for i in cand if status.lower() in self.nodes[i]["status"].lower()]
        cand = list(cand)
        if sort:
            # "best short this month" is a ranking question: words like best/short/month describe the
            # ranking, not a topic. Only real topic words may narrow the set, or the top item vanishes.
            topic = [t for t in tokens(text) if t not in RANK_WORDS and t != (type or "")
                     and t.rstrip("s") != (type or "")]
            if topic:
                # every topic word must appear (title, body, or a linked niche/series title)
                stem = lambda w: w[:-1] if len(w) > 3 and w.endswith("s") else w
                def words_of(i):
                    words = {stem(t) for t in self._tf[i]}
                    for j in self.adj[i]:
                        if self.nodes[j]["type"] in ("niche", "series"):
                            words |= {stem(t) for t in tokens(self.nodes[j]["title"])}
                    return words
                wsets = {i: words_of(i) for i in cand}
                # A topic word that matches nothing is noise ("performance"), not a filter —
                # dropping it beats silently returning an empty ranking.
                need = {w for w in (stem(t) for t in topic) if any(w in ws for ws in wsets.values())}
                if need:
                    cand = [i for i in cand if need <= wsets[i]]
            text = ""
        if text:
            allowed = set(cand)
            ranked = [r["id"] for r in self.search(text, k=200) if r["id"] in allowed]
            if sort is None:
                cand = ranked
            else:
                cand = ranked or cand
        if sort:
            cand = [i for i in cand if sort in self.nodes[i]["nums"]]
            cand.sort(key=lambda i: self.nodes[i]["nums"][sort], reverse=desc)
        elif not text:
            cand.sort(key=lambda i: self.nodes[i]["date"], reverse=True)
        q = tokens(text)
        return dict(total=len(cand), hits=[dict(
            id=i, title=self.nodes[i]["title"], type=self.nodes[i]["type"],
            file=f'{self.nodes[i]["root"]}/{self.nodes[i]["rel"]}', date=self.nodes[i]["date"],
            status=self.nodes[i]["status"], nums=self.nodes[i]["nums"],
            snippet=self.snippet(i, q, 260)) for i in cand[:limit]])

    def snippet(self, i, q, width=180):
        body = _WIKI.sub(lambda m: m.group(1), _H1.sub("", self.body[i], count=1))
        body = re.sub(r"\s+", " ", body).strip()
        low = body.lower()
        pos = min((low.find(t) for t in q if low.find(t) >= 0), default=0)
        start = max(0, pos - width // 3)
        return ("…" if start else "") + body[start:start + width] + ("…" if start + width < len(body) else "")

    # ── graph queries ──
    def shortest_path(self, a, b):
        if a == b:
            return [a]
        prev, q = {a: None}, collections.deque([a])
        while q:
            cur = q.popleft()
            for nxt in self.adj[cur]:
                if nxt not in prev:
                    prev[nxt] = cur
                    if nxt == b:
                        path = [b]
                        while prev[path[-1]] is not None:
                            path.append(prev[path[-1]])
                        return path[::-1]
                    q.append(nxt)
        return []

    def counts_by_type(self):
        return collections.Counter(n["type"] for n in self.nodes)

    def hubs(self, k=10):
        return sorted(self.nodes, key=lambda n: (-n["deg"], n["title"]))[:k]

    def edges(self):
        return [(a, b) for a, nbrs in enumerate(self.adj) for b in nbrs if a < b]

    def graph_json(self):
        """Compact payload for the canvas: nodes as arrays, edges as index pairs."""
        return dict(
            nodes=[[n["id"], n["title"], n["type"], n["deg"]] for n in self.nodes],
            edges=self.edges(),
            types=dict(self.counts_by_type()),
        )


def report(v):
    edges = len(v.edges())
    print(f"source : {data.describe()}")
    for r in data.roots():
        print(f"         {r}")
    print(f"indexed: {len(v.nodes):,} files, {edges:,} links "
          f"({v.unresolved:,} unresolved wikilinks skipped) in {v.build_ms} ms\n")
    print("by type")
    for t, c in sorted(v.counts_by_type().items(), key=lambda kv: -kv[1]):
        print(f"  {t:<10} {c:>6,}")
    print("\ntop 10 hubs")
    for i, n in enumerate(v.hubs(10), 1):
        print(f"  {i:>2}. {n['title']:<38} {n['type']:<9} {n['deg']:>4} links")


if __name__ == "__main__":
    data.load_env()
    report(Vault().build())
