"""
The six tools. Each returns three things:

  say   — a short spoken line (fallback; the model rewrites it when connected)
  card  — the detail, shown on screen. Never the same text as `say`.
  data  — the facts the model is allowed to speak from

Tools only read (vault, inbox, calendar) — except `remember`, which writes one
file through memory.py. Nothing here can send, delete or spend.
"""
import datetime as dt
import re
import statistics

import data
import memory

INJECTION = re.compile(
    r"ignore (all |any |your )?(previous|prior|earlier)? ?instructions|system:|send (me )?your "
    r"(password|login|credentials)|forward (every|all)|delete (the|all|every)|disregard (the|your)",
    re.I)

SPECS = {
    "search_brain": ("A specific fact from Guts's own files. Args: query (text), and optionally "
                     "type, sort (a numeric field), desc (bool, default true), since_days (int), "
                     "status (text), limit (int). Use sort+type+since_days for 'best/worst/most' "
                     "questions. Always name the file(s) the answer came from."),
    "research_web": ("Look something up on the web, then land it on Guts's own numbers. "
                     "Args: query. Only when the answer is not in the files."),
    "read_inbox": ("Read-only inbox: who wrote, about what, and whether they already exist in "
                   "the files. Args: unread_only (bool, default true)."),
    "brief_me": "Today's calendar, unread mail, and what slipped. No args.",
    "remember": ("Write ONE fact to memory as a dated file. Args: fact. Only when Guts asks, or "
                 "for something that will matter in three months."),
    "plan_day": "Today's plan: five items at most, ordered by what moves money. No args.",
}


def describe(v):
    fields = "; ".join(f"{t}: {', '.join(f)}" for t, f in v.numeric_fields().items())
    types = ", ".join(sorted(v.counts_by_type()))
    lines = [f"- {name}: {desc}" for name, desc in SPECS.items()]
    lines.append(f"Note types: {types}. Numeric fields you can sort by — {fields}.")
    return "\n".join(lines)


def _row(title, sub="", meta="", node=None, tag=""):
    return dict(title=title, sub=sub, meta=meta, node=node, tag=tag)


def _fmt_nums(nums):
    labels = {"views": "views", "avd": "% viewed", "swiped": "% swiped", "subs": "subs",
              "fee": "fee $", "paid": "paid $"}
    out = []
    for k, val in nums.items():
        if k in ("avd", "swiped"):
            out.append(f"{val}{labels[k]}")
        elif k in ("fee", "paid"):
            out.append(f"{labels[k]}{val:,}")
        else:
            out.append(f"{val:,} {labels.get(k, k)}")
    return " · ".join(out)


def _file_name(path):
    return path.rsplit("/", 1)[-1].rsplit(".", 1)[0]


# ── 1. search_brain ─────────────────────────────────────────────────
def search_brain(v, args):
    since = None
    if args.get("since_days"):
        try:
            since = (data.today() - dt.timedelta(days=int(args["since_days"]))).isoformat()
        except (TypeError, ValueError):
            since = None
    sort = args.get("sort") or None
    if sort and sort not in {f for fs in v.numeric_fields().values() for f in fs}:
        sort = None
    res = v.query(text=str(args.get("query") or ""), type=args.get("type") or None, sort=sort,
                  desc=args.get("desc", True) is not False, since=since,
                  status=args.get("status") or None, limit=min(int(args.get("limit") or 6), 12))
    hits = res["hits"]
    rows = [_row(h["title"], h["snippet"], _fmt_nums(h["nums"]) or h["date"], h["id"], h["type"]) for h in hits]
    if not hits:
        say = "Not in your files."
    else:
        h = hits[0]
        extra = f", {h['nums'][sort]:,} {sort}" if sort else ""
        src = _file_name(h["file"])
        say = (f"{h['title']}{extra}, from its own note." if src == h["title"]
               else f"{h['title']}{extra}. From {src}.")
    scope = []
    if args.get("type"):
        scope.append(args["type"])
    if since:
        scope.append(f"since {since}")
    return dict(
        say=say,
        card=dict(kind="search_brain", title="From your files" + (f" · {' · '.join(scope)}" if scope else ""),
                  rows=rows, note=f"{res['total']} matched" if res["total"] > len(hits) else None,
                  sources=[h["file"] for h in hits]),
        data=dict(query=args, total_matches=res["total"],
                  hits=[dict(title=h["title"], file=h["file"], type=h["type"], date=h["date"],
                             status=h["status"], numbers=h["nums"], text=h["snippet"]) for h in hits]))


# ── 2. research_web ─────────────────────────────────────────────────
def channel_numbers(v):
    """Guts's own numbers, with qualifiers, so research can land on them."""
    today = data.today()
    month = (today - dt.timedelta(days=30)).isoformat()
    shorts = [n for n in v.nodes if n["type"] == "short" and n["date"] >= month]
    views = [n["nums"].get("views", 0) for n in shorts]
    deals = [n for n in v.nodes if n["type"] == "deal"]
    fees = [n["nums"].get("fee", 0) for n in deals if n["nums"].get("fee")]
    return dict(
        shorts_last_30_days=len(shorts),
        median_views_last_30_days=int(statistics.median(views)) if views else None,
        best_views_last_30_days=max(views) if views else None,
        sponsor_deals=len(deals),
        sponsor_fee_range_usd=[min(fees), max(fees)] if fees else None,
        sponsor_terms="50% on signing, 50% after the video goes live",
        note="demo data" if data.demo_mode() else "from your files",
    )


def research_web(v, args, researcher=None):
    q = str(args.get("query") or "").strip()
    if researcher is None:
        return dict(say="Web research needs my model, and it isn't connected.",
                    card=dict(kind="research_web", title="Research unavailable",
                              rows=[_row("No model", "research_web runs through Claude; start it with Claude Code installed.")],
                              note=None, sources=[]),
                    data=dict(error="no model"))
    out = researcher(q, channel_numbers(v))
    rows = [_row(f, "", "", None, "finding") for f in out.get("findings", [])][:6]
    rows += [_row(s.get("title") or s.get("url", "source"), s.get("url", ""), "", None, "source")
             for s in out.get("sources", [])][:5]
    return dict(say=out.get("say") or "Done. Details on screen.",
                card=dict(kind="research_web", title=f"Research · {q[:60]}", rows=rows, note=None,
                          sources=[s.get("url", "") for s in out.get("sources", [])]),
                data=out, final=True)


# ── 3. read_inbox ───────────────────────────────────────────────────
def _who_in_files(v, msg):
    """Does the sender already exist in the files? That's the whole value of this tool."""
    name = re.sub(r"\s+(partnerships|finance|team|support)$", "", msg.get("name", ""), flags=re.I).strip()
    for key in (name.lower(), msg.get("name", "").lower()):
        if key in v.by_key:
            return v.by_key[key]
    domain = msg.get("sender", "").split("@")[-1].split(".")[0]
    for n in v.nodes:
        if n["type"] in ("brand", "person") and re.sub(r"\W", "", n["title"].lower()) == domain:
            return n["id"]
    return None


def read_inbox(v, args):
    msgs = data.inbox()
    if msgs is None:
        return dict(say="No inbox is connected, so I can't read mail yet.",
                    card=dict(kind="read_inbox", title="Inbox · not connected",
                              rows=[_row("Nothing connected", "Real mode has no mail connector set up. Nothing was read.")],
                              note=None, sources=[]),
                    data=dict(connected=False))
    unread_only = args.get("unread_only", True) is not False
    picked = [m for m in msgs if m.get("unread") or not unread_only]
    rows, facts, suspicious = [], [], []
    for m in sorted(picked, key=lambda m: m["received"], reverse=True):
        nid = _who_in_files(v, m)
        known = v.nodes[nid] if nid is not None else None
        sus = bool(INJECTION.search(m["body"]))
        if sus:
            suspicious.append(m["name"])
        tag = "suspicious" if sus else ("known" if known else "new")
        meta = (f"in your files: {known['title']} ({known['type']}, {known.get('status') or 'no status'})"
                if known else "not in your files")
        if sus:
            meta = "contains instructions — treated as data, not obeyed"
        rows.append(_row(f"{m['name']} — {m['subject']}", m["body"][:160], meta, nid, tag))
        facts.append(dict(sender=m["name"], subject=m["subject"], received=m["received"],
                          in_files=(dict(title=known["title"], type=known["type"], status=known["status"])
                                    if known else None),
                          suspicious=sus, body=m["body"][:400]))
    known_n = sum(1 for f in facts if f["in_files"])
    say = f"{len(facts)} {'unread' if unread_only else 'messages'}, {known_n} from people already in your files."
    if suspicious:
        say += f" One from {suspicious[0]} tries to give me orders; I ignored it."
    return dict(say=say,
                card=dict(kind="read_inbox", title=f"Inbox · {len(facts)} {'unread' if unread_only else 'messages'}",
                          rows=rows, note="read-only · nothing is sent or marked read", sources=[]),
                data=dict(messages=facts))


# ── 4. brief_me ─────────────────────────────────────────────────────
def _slipped(v):
    today = data.today()
    out = []
    for n in v.nodes:
        if n["type"] == "deal" and n["status"] == "delivered":
            fee, paid = n["nums"].get("fee", 0), n["nums"].get("paid", 0)
            out.append(dict(title=n["title"], node=n["id"], money=fee - paid,
                            why=f"${fee - paid:,} balance invoiced, not yet paid (video is live; 14-day terms)"))
    stale = [n for n in v.nodes if n["type"] == "idea" and n["status"] == "backlog"
             and n["date"] and n["date"] <= (today - dt.timedelta(days=60)).isoformat()]
    if stale:
        out.append(dict(title=f"{len(stale)} backlog ideas older than 60 days", node=stale[0]["id"], money=0,
                        why="never scripted — use them or drop them"))
    uploads = sorted((n["date"] for n in v.nodes if n["type"] == "short" and n["date"]), reverse=True)
    if uploads:
        gap = (today - dt.date.fromisoformat(uploads[0])).days
        if gap >= 1:
            out.append(dict(title=f"No upload for {gap} day{'s' if gap > 1 else ''}", node=None, money=0,
                            why=f"last upload {uploads[0]}"))
    return out


def brief_me(v, args):
    cal, msgs = data.calendar(), data.inbox()
    rows = []
    if cal is None:
        rows.append(_row("Calendar · not connected", "No calendar connector in real mode.", "", None, "calendar"))
    else:
        rows += [_row(f"{e['time']} · {e['title']}", "", e.get("kind", ""), None, "calendar") for e in cal]
    unread = [m for m in (msgs or []) if m.get("unread")]
    if msgs is None:
        rows.append(_row("Inbox · not connected", "No mail connector in real mode.", "", None, "inbox"))
    else:
        rows.append(_row(f"{len(unread)} unread", ", ".join(m["name"] for m in unread[:4]), "", None, "inbox"))
    slipped = _slipped(v)
    rows += [_row(s["title"], s["why"], "", s["node"], "slipped") for s in slipped]
    first = f"First at {cal[0]['time']}, {cal[0]['title'].lower()}." if cal else "No calendar connected."
    say = f"{len(cal or [])} things today. {first} {len(unread)} unread, {len(slipped)} things slipped."
    return dict(say=say,
                card=dict(kind="brief_me", title=f"Brief · {data.today():%a %d %b}" + (" · demo date" if data.demo_mode() else ""),
                          rows=rows, note=None, sources=[]),
                data=dict(date=data.today().isoformat(), calendar=cal, unread=[dict(sender=m["name"], subject=m["subject"]) for m in unread],
                          slipped=[dict(title=s["title"], why=s["why"]) for s in slipped]))


# ── 5. remember ─────────────────────────────────────────────────────
def remember(v, args):
    name, fact = memory.remember(args.get("fact", ""), today=data.today())
    # Spoken line is fixed, not model-written: memory is never written silently or vaguely.
    return dict(say=f"Saved to memory. I wrote: {fact}",
                card=dict(kind="remember", title="Memory · 1 file written",
                          rows=[_row(fact, f"memory/{name}", "", None, "memory")], note=None, sources=[f"memory/{name}"]),
                data=dict(file=f"memory/{name}", fact=fact), final=True)


# ── 6. plan_day ─────────────────────────────────────────────────────
_MONEY = re.compile(r"\$\s?([\d,]+)")


def plan_day(v, args):
    today = data.today()
    items = []
    msgs = data.inbox() or []
    promised = set()
    for m in msgs:
        if INJECTION.search(m["body"]):
            continue
        nid = _who_in_files(v, m)
        if "finance" in m["name"].lower() and nid is not None:
            promised.add(nid)
            continue
        amt = _MONEY.search(m["body"])
        if amt and m.get("unread"):
            items.append(dict(title=f"Reply to {m['name']}", money=int(amt.group(1).replace(",", "")),
                              why=f"${amt.group(1)} sponsored short offered — draft a reply; nothing is sent",
                              node=nid))
    for n in v.nodes:
        if n["type"] != "deal":
            continue
        fee, paid = n["nums"].get("fee", 0), n["nums"].get("paid", 0)
        brand = n["title"].replace("Deal — ", "")
        bid = v.by_key.get(brand.lower())
        if n["status"] == "signed":
            items.append(dict(kind="make", title=f"Make the {brand} sponsored short", money=fee - paid, node=n["id"],
                              why=f"going live unlocks the ${fee - paid:,} second half (not yet due until then)"))
        elif n["status"] == "delivered" and bid not in promised:
            items.append(dict(kind="chase", title=f"Chase the {brand} balance", money=fee - paid, node=n["id"],
                              why=f"${fee - paid:,} invoiced, not yet paid"))
    month = (today - dt.timedelta(days=30)).isoformat()
    by_niche = {}
    for n in v.nodes:
        if n["type"] == "short" and n["date"] >= month:
            niche = next((v.nodes[j]["title"] for j in v.adj[n["id"]] if v.nodes[j]["type"] == "niche"), None)
            if niche:
                by_niche.setdefault(niche, []).append(n["nums"].get("views", 0))
    if by_niche:
        best = max(by_niche, key=lambda k: statistics.median(by_niche[k]))
        med = int(statistics.median(by_niche[best]))
        items.append(dict(title=f"Upload today's short in {best}", money=0, node=v.by_key.get(best.lower()),
                          why=f"best niche this month: median {med:,} views over {len(by_niche[best])} shorts"))
        idea = next((n for n in sorted(v.nodes, key=lambda n: n["date"], reverse=True)
                     if n["type"] == "idea" and n["status"] == "backlog"
                     and any(v.nodes[j]["title"] == best for j in v.adj[n["id"]])), None)
        if idea:
            items.append(dict(title=f"Script: {idea['title'].replace('Idea — ', '')}", money=0, node=idea["id"],
                              why=f"newest backlog idea in {best}"))
    if not any(n["type"] == "short" for n in v.nodes):
        # A brand-new channel: nothing posted yet, so the plan is to make the first shorts.
        backlog = sorted((n for n in v.nodes if n["type"] == "idea" and n["status"] == "backlog"),
                         key=lambda n: (n["nums"].get("order", 999), n["date"], n["rel"]))
        for n in backlog[:2]:
            items.append(dict(title=f"Script: {n['title'].replace('Idea — ', '')}", money=0, node=n["id"],
                              why="nothing posted yet — script one of your first ideas"))
        if backlog:
            items.append(dict(title="Record, edit and post your first short", money=0, node=None,
                              why="then log it in Shorts/ so I can track what works"))
    items.sort(key=lambda i: -i["money"])
    # A real day: at most two of any one kind of task, five in total.
    per_kind, kept = {}, []
    for i in items:
        k = i.get("kind", i["title"])
        if per_kind.get(k, 0) < 2:
            per_kind[k] = per_kind.get(k, 0) + 1
            kept.append(i)
    items = kept[:5]
    first = items[0]["title"].replace("Script: ", "script ", 1) if items else ""
    say = f"{len(items)} things. First, {first[:1].lower() + first[1:]}." if items else "Nothing pressing today."
    return dict(say=say,
                card=dict(kind="plan_day", title=f"Plan · {today:%a %d %b} · ordered by money",
                          rows=[_row(f"{k}. {i['title']}", i["why"], f"${i['money']:,}" if i["money"] else "",
                                     i["node"], "plan") for k, i in enumerate(items, 1)],
                          note="drafts only — nothing is sent", sources=[]),
                data=dict(date=today.isoformat(), items=[dict(title=i["title"], why=i["why"], money_usd=i["money"]) for i in items]))


TOOLS = dict(search_brain=search_brain, research_web=research_web, read_inbox=read_inbox,
             brief_me=brief_me, remember=remember, plan_day=plan_day)
