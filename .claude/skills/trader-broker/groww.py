#!/usr/bin/env python3
"""Groww -> the trader skills' own files, for NSE (.NS) day trades.

Claude reads your Groww account through the Groww connector (MCP) and saves what a
tool returned as a JSON file. This script turns that file into the files the trader
skills already read. It never talks to Groww itself and never places an order: the
Groww connector has no order tool, so you place orders in the Groww app.

    python3 groww.py prices LTP.json --symbols RELIANCE.NS,TCS.NS   # get_ltp -> trader/prices.json
    python3 groww.py account MARGIN.json [--positions POS.json]       # cash and positions -> trader/portfolio.json
    python3 groww.py candles RELIANCE.NS CANDLES.json                  # 5-min candles -> trader/groww/RELIANCE.NS.json
    python3 groww.py fill RELIANCE.NS POS.json --side buy             # the fill Groww shows -> ticket.py fill

The Groww tools, and what to save from each:
  get_ltp(search_queries=["RELIANCE", ...], segment="CASH", query_type="Stocks")   live prices
  get_available_margin_details()                                                 cash
  get_my_trading_positions_today()                                               today's positions and fills
  fetch_historical_candle_data(company_name=..., interval_in_minutes=5, ...)     5-minute candles

prices   keeps the NSE quotes only ("NSE-<company>" keys), writes SYMBOL.NS, and merges into
         trader/prices.json with Groww's own time, so the budget and the risk check see a
         fresh exchange price. --symbols keeps just the ones you asked for (get_ltp also
         returns look-alikes: RELIANCE brings RPOWER and RELINFRA).
account  cash = clear_cash (the money in the account; MIS leverage is not counted, this pack
         does not use margin). Positions with an NSE symbol become portfolio positions.
candles  writes the candles as a Yahoo v8 chart, which trader-entry (--offline), trader-exit
         and trader-timemachine (--offline) read as they are. Bars 09:15 to 15:10 IST are
         kept; the 15:15 closing-auction stub and the 15:25 closing price are left out,
         as Yahoo leaves them out.
fill     reads today's position for the symbol and prints the ticket.py fill command with
         Groww's quantity and average price (it runs nothing).

Exit code 0 when it wrote something, 1 when it could not (the reason is one plain line).
"""

import argparse
import datetime
import json
import os
import sys

IST = datetime.timedelta(hours=5, minutes=30)
SESSION = (datetime.time(9, 15), datetime.time(15, 15))   # the bars the skills use for NSE


class GrowwError(Exception):
    pass


def read_tool_json(path):
    """A saved Groww tool answer: the whole answer or just its "result". '-' reads stdin."""
    try:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except OSError as e:
        raise GrowwError("cannot read %s: %s" % (path, e.strerror or e))
    try:
        doc = json.loads(text)
    except ValueError as e:
        raise GrowwError("%s is not JSON: %s" % (path, e))
    if isinstance(doc, dict) and isinstance(doc.get("result"), dict):
        return doc["result"], doc.get("result_timestamp")
    if isinstance(doc, dict):
        return doc, doc.get("result_timestamp")
    raise GrowwError("%s is not a Groww tool answer (want a JSON object)" % path)


def ist_stamp_to_utc(text):
    """'2026-12-03 Thursday 01:26:28 AM IST' -> naive UTC datetime, or None."""
    if not text:
        return None
    parts = str(text).replace(" IST", "").split()
    try:
        if len(parts) >= 4:
            local = datetime.datetime.strptime("%s %s %s" % (parts[0], parts[2], parts[3]), "%Y-%m-%d %I:%M:%S %p")
        else:
            local = datetime.datetime.strptime(" ".join(parts[:2]), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return local - IST


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def iso(utc):
    return utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def ns(symbol):
    """Groww's trading symbol (RELIANCE, M&M, BAJAJ-AUTO) -> the Yahoo .NS symbol, unchanged otherwise."""
    s = str(symbol or "").strip().upper()
    return s if s.endswith(".NS") else s + ".NS"


def read_json_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path, doc):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)


def money(x):
    return "₹{:,.2f}".format(x)


# ---------------------------------------------------------------- prices

def ltp_quotes(result):
    """get_ltp's result -> {SYMBOL.NS: {price, prev_close, ...}} for the NSE quotes."""
    rows = (result or {}).get("ltp_results") or {}
    out = {}
    for key, q in rows.items():
        if not str(key).upper().startswith("NSE-") or not isinstance(q, dict):
            continue
        p = q.get("ltp")
        if p is None or not q.get("symbol"):
            continue
        try:
            p = float(p)
        except (TypeError, ValueError):
            continue
        if p <= 0:
            continue
        out[ns(q["symbol"])] = {"price": p, "prev_close": q.get("prev_close"), "company": str(key)[4:]}
    return out


def cmd_prices(a):
    result, stamp = read_tool_json(a.file)
    quotes = ltp_quotes(result)
    want = [ns(s) for s in a.symbols.split(",") if s.strip()] if a.symbols else None
    if want:
        missing = [s for s in want if s not in quotes]
        quotes = {s: q for s, q in quotes.items() if s in want}
        if missing:
            print("No NSE price from Groww for %s: ask get_ltp with the company's name." % ", ".join(missing))
    if not quotes:
        raise GrowwError("no NSE prices in %s" % a.file)
    t = ist_stamp_to_utc(stamp) or utc_now()
    old = read_json_file(a.out)
    prices, detail = dict(old.get("prices") or {}), dict(old.get("detail") or {})
    for s, q in quotes.items():
        prices[s] = q["price"]
        detail[s] = {"prev_close": q["prev_close"], "time": iso(t), "source": "groww", "fetched": iso(t)}
    write_json(a.out, {"as_of": iso(t), "source": "groww",
                       "note": ("Groww's last traded prices (NSE), read through the Groww connector. "
                                "detail.time is when Groww answered."),
                       "prices": prices, "detail": detail})
    for s in sorted(quotes):
        print("%-14s %s" % (s, money(quotes[s]["price"])))
    print("Wrote %d Groww price%s to %s (as of %s IST)." % (len(quotes), "" if len(quotes) == 1 else "s", a.out,
                                                            (t + IST).strftime("%Y-%m-%d %H:%M:%S")))
    return 0


# ---------------------------------------------------------------- account

def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def groww_positions(result):
    """get_my_trading_positions_today's result -> [{ticker, shares, price, product}] for NSE rows with shares."""
    out = []
    for p in (result or {}).get("positions") or []:
        if not isinstance(p, dict):
            continue
        if str(p.get("exchange") or "NSE").upper() != "NSE":
            continue
        sym = p.get("trading_symbol") or p.get("symbol")
        if not sym:
            continue
        q = _num(p.get("quantity"))
        if q is None:
            q = (_num(p.get("credit_quantity")) or 0) - (_num(p.get("debit_quantity")) or 0)
        price = _num(p.get("net_price")) or _num(p.get("credit_price")) or _num(p.get("average_price"))
        out.append({"ticker": ns(sym), "shares": q, "price": price, "product": p.get("product"),
                    "bought": _num(p.get("credit_quantity")), "buy_price": _num(p.get("credit_price")),
                    "sold": _num(p.get("debit_quantity")), "sell_price": _num(p.get("debit_price"))})
    return out


def cmd_account(a):
    result, stamp = read_tool_json(a.margin)
    cash = _num(result.get("clear_cash"))
    if cash is None:
        raise GrowwError("%s has no clear_cash: save what get_available_margin_details returned" % a.margin)
    t = ist_stamp_to_utc(stamp) or utc_now()
    doc = read_json_file(a.out)
    doc.update({"cash": cash, "currency": "INR", "source": "groww", "as_of": iso(t)})
    if a.positions:
        pres, _ = read_tool_json(a.positions)
        rows = [p for p in groww_positions(pres) if p["shares"]]
        doc["positions"] = [{"ticker": p["ticker"], "shares": p["shares"],
                             "lots": [{"shares": p["shares"], "cost": round(p["shares"] * (p["price"] or 0), 2)}]}
                            for p in rows]
    write_json(a.out, doc)
    print("Groww cash %s (clear cash; MIS leverage is not counted)." % money(cash))
    if a.positions:
        if doc["positions"]:
            for p in doc["positions"]:
                print("  open: %s %g shares" % (p["ticker"], p["shares"]))
        else:
            print("  no open positions today")
    if cash <= 0:
        print("Note: no cash in the Groww account, so trader-budget will size every trade to 0 shares.")
    print("Wrote %s." % a.out)
    return 0


# ---------------------------------------------------------------- candles

def candles_to_chart(symbol, result):
    """fetch_historical_candle_data's result -> a Yahoo v8 chart JSON for symbol (5-minute bars)."""
    rows = (result or {}).get("candles")
    if not isinstance(rows, list) or not rows:
        raise GrowwError("no candles in the Groww answer")
    ts, o, h, l, c, v = [], [], [], [], [], []
    for r in rows:
        try:
            local = datetime.datetime.strptime(str(r["timestamp"])[:19], "%Y-%m-%dT%H:%M:%S")
        except (KeyError, ValueError):
            continue
        if not SESSION[0] <= local.time() < SESSION[1] or local.weekday() > 4:
            continue   # the closing-auction stub (15:15) and the closing price (15:25) are not trading bars
        utc = local - IST
        ts.append(int(utc.replace(tzinfo=datetime.timezone.utc).timestamp()))
        o.append(r.get("open"))
        h.append(r.get("high"))
        l.append(r.get("low"))
        c.append(r.get("close"))
        v.append(r.get("volume") or 0)
    if not ts:
        raise GrowwError("no candles between 09:15 and 15:15 IST in the Groww answer")
    return {"chart": {"result": [{
        "meta": {"symbol": symbol, "currency": "INR", "exchangeName": "NSI", "instrumentType": "EQUITY",
                 "exchangeTimezoneName": "Asia/Kolkata", "timezone": "IST", "gmtoffset": 19800,
                 "dataGranularity": "5m", "regularMarketPrice": c[-1], "source": "groww"},
        "timestamp": ts,
        "indicators": {"quote": [{"open": o, "high": h, "low": l, "close": c, "volume": v}]}}],
        "error": None}}


def cmd_candles(a):
    sym = ns(a.symbol)
    result, _ = read_tool_json(a.file)
    doc = candles_to_chart(sym, result)
    out = a.out or os.path.join("trader", "groww", sym + ".json")
    write_json(out, doc)
    ts = doc["chart"]["result"][0]["timestamp"]
    first = datetime.datetime.fromtimestamp(ts[0], datetime.timezone.utc).replace(tzinfo=None) + IST
    last = datetime.datetime.fromtimestamp(ts[-1], datetime.timezone.utc).replace(tzinfo=None) + IST
    days = sorted({(datetime.datetime.fromtimestamp(t, datetime.timezone.utc).replace(tzinfo=None) + IST).date()
                   for t in ts})
    print("Wrote %d Groww 5-minute bars for %s, %s to %s IST (%d session%s), to %s."
          % (len(ts), sym, first.strftime("%Y-%m-%d %H:%M"), last.strftime("%Y-%m-%d %H:%M"), len(days),
             "" if len(days) == 1 else "s", out))
    print("Use it with --offline %s (trader-entry, trader-timemachine)." % out)
    return 0


# ---------------------------------------------------------------- fill

def cmd_fill(a):
    sym = ns(a.symbol)
    result, _ = read_tool_json(a.file)
    rows = [p for p in groww_positions(result) if p["ticker"] == sym]
    if not rows:
        raise GrowwError("Groww shows no position in %s today: nothing filled yet" % sym)
    p = rows[0]
    if a.side == "buy":
        qty, price = p["bought"] or p["shares"], p["buy_price"] or p["price"]
    else:
        qty, price = p["sold"], p["sell_price"]
    if not qty or not price:
        raise GrowwError("Groww shows no %s fill in %s today" % (a.side, sym))
    here = os.path.dirname(os.path.abspath(__file__))
    print("Groww: %s %g %s at an average %s." % (a.side, qty, sym, money(price)))
    print("Record it: python3 %s fill --symbol %s --side %s --qty %g --price %.2f"
          % (os.path.join(here, "ticket.py"), sym, a.side, qty, price))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Groww connector answers -> the trader skills' files (NSE).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prices", help="get_ltp -> trader/prices.json")
    p.add_argument("file", help="the saved get_ltp answer (JSON), or - for stdin")
    p.add_argument("--symbols", help="keep only these, e.g. RELIANCE.NS,TCS.NS")
    p.add_argument("--out", default="trader/prices.json")
    p = sub.add_parser("account", help="get_available_margin_details (+ positions) -> trader/portfolio.json")
    p.add_argument("margin", help="the saved get_available_margin_details answer (JSON)")
    p.add_argument("--positions", help="the saved get_my_trading_positions_today answer (JSON)")
    p.add_argument("--out", default="trader/portfolio.json")
    p = sub.add_parser("candles", help="fetch_historical_candle_data -> a Yahoo chart file")
    p.add_argument("symbol", help="the .NS symbol, e.g. RELIANCE.NS")
    p.add_argument("file", help="the saved fetch_historical_candle_data answer (JSON)")
    p.add_argument("--out", help="default trader/groww/SYMBOL.NS.json")
    p = sub.add_parser("fill", help="today's Groww position -> the ticket.py fill command")
    p.add_argument("symbol")
    p.add_argument("file", help="the saved get_my_trading_positions_today answer (JSON)")
    p.add_argument("--side", choices=["buy", "sell"], default="buy")
    a = ap.parse_args(argv)
    try:
        return {"prices": cmd_prices, "account": cmd_account, "candles": cmd_candles, "fill": cmd_fill}[a.cmd](a)
    except GrowwError as e:
        print("groww.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
