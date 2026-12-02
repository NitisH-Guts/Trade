"""NSE (India) tests: a Yahoo .NS symbol runs every skill on the NSE's rules.

  - the symbol stays exactly as Yahoo writes it: RELIANCE.NS, never RELIANCE-NS
  - India time (IST, UTC+05:30), the session 09:15 to 15:30, NSE's 2026 holidays
  - every day trade is closed by 15:15 IST
  - prices for .NS symbols print in rupees, not dollars
  - anything that is not .NS keeps the New York rules (the other test files check those)

Fixtures in tests/fixtures/nse/, all real Yahoo data for NSE stocks (Asia/Kolkata,
INR), taken from the India port of this pack (india-day-trader-skill, MIT):
  RELIANCE.NS.json.gz           60 sessions of 5-minute bars to 2026-10-23
  nifty50-5m-2026-10-19.json.gz the NIFTY 50's 5-minute bars on Monday 2026-10-19
                                (a bundle keyed by the .NS symbol)
  daily-spark-2026-10-23.json   a daily spark answer for 40 NSE stocks (BAJAJ-AUTO.NS among them)
  yahoo-RELIANCE.NS.json        a 1-day quote, RELIANCE.NS at 1170.50 on 2026-10-23
  news/                         an RSS headline feed and a chart for RELIANCE.NS
"""

import datetime
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

from _load import load, FIX

entry = load("trader-entry", "entry")
exitp = load("trader-exit", "exit")
tm = load("trader-timemachine", "timemachine")
size = load("trader-budget", "size")
risk = load("trader-risk", "check")
ticket = load("trader-broker", "ticket")
alerts = load("trader-alerts", "alerts")
scan = load("trader-scanner", "scan")
news = load("trader-news", "news")
facts = load("trader-analyst", "facts")

NSE = os.path.join(FIX, "nse")
REL = os.path.join(NSE, "RELIANCE.NS.json.gz")
NIFTY = os.path.join(NSE, "nifty50-5m-2026-10-19.json.gz")
SPARK = os.path.join(NSE, "daily-spark-2026-10-23.json")
RUPEE = "₹"
SCRIPTS = (entry, exitp, tm, size, risk, ticket, alerts, scan)


def run(mod, argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = mod.main(argv)
    return code, out.getvalue(), err.getvalue()


class InTmp(unittest.TestCase):
    """Each test runs in its own folder, so trader/*.json never leaks between tests."""

    def setUp(self):
        self.old = os.getcwd()
        self.dir = tempfile.mkdtemp()
        os.chdir(self.dir)
        os.makedirs("trader")

    def tearDown(self):
        os.chdir(self.old)
        shutil.rmtree(self.dir)
        for m in SCRIPTS:
            m.set_market(False)

    def write(self, path, doc):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)

    def plan(self, **over):
        """The RELIANCE.NS reel, Monday 2026-10-19: entry.py -> exit.py, written to trader/plan.json."""
        code, _, err = run(entry, ["check", "RELIANCE.NS", "--now", "2026-10-19 09:50", "--offline", REL,
                                   "--write"])
        self.assertEqual(code, 0, err)
        args = ["plan", "--stop", "or-mid", "--target", "1R", "--now", "2026-10-19 09:50", "--write"]
        for k, v in over.items():
            args += ["--" + k.replace("_", "-"), v]
        code, out, err = run(exitp, args)
        self.assertEqual(code, 0, err)
        with open("trader/plan.json", encoding="utf-8") as fh:
            return json.load(fh), out


class Symbols(unittest.TestCase):
    def test_ns_stays_as_yahoo_writes_it(self):
        self.assertEqual(entry.yahoo_symbol("reliance.ns"), "RELIANCE.NS")
        self.assertEqual(news.yahoo_symbol("RELIANCE.NS"), "RELIANCE.NS")
        self.assertEqual(scan.to_yahoo("BAJAJ-AUTO.NS"), "BAJAJ-AUTO.NS")
        self.assertEqual(scan.from_yahoo("BAJAJ-AUTO.NS"), "BAJAJ-AUTO.NS")
        self.assertIn("/RELIANCE.NS?", tm.chart_url("RELIANCE.NS"))
        self.assertIn("/RELIANCE.NS?", alerts.yahoo_url("RELIANCE.NS"))
        self.assertIn("/M%26M.NS?", tm.chart_url("M&M.NS"))
        for m in (entry, scan, news, alerts, tm):
            text = json.dumps([getattr(m, f)(s) for f in ("yahoo_symbol", "to_yahoo", "chart_url", "yahoo_url")
                               if hasattr(m, f) for s in ("RELIANCE.NS", "TCS.NS")])
            self.assertNotIn("-NS", text, m.__name__)

    def test_ampersand_is_escaped_in_every_yahoo_url(self):
        # M&M.NS: a bare & would end the symbol list (spark) or the path (chart) at "M"
        self.assertIn("/M%26M.NS?", alerts.yahoo_url("M&M.NS"))
        self.assertIn("/M%26M.NS?", entry.chart_path("M&M.NS", "1d", "5m"))
        self.assertIn("/M%26M.NS?", scan.chart_path("M&M.NS", "1d", "5m"))
        self.assertIn("symbols=LT.NS,M%26M.NS,TCS.NS&", scan.spark_path(["LT.NS", "M&M.NS", "TCS.NS"], "1d", "5m"))

    def test_us_symbols_still_get_yahoos_dash(self):
        self.assertEqual(entry.yahoo_symbol("BRK.B"), "BRK-B")
        self.assertEqual(scan.to_yahoo("BRK.B"), "BRK-B")
        self.assertEqual(scan.from_yahoo("BRK-B"), "BRK.B")
        self.assertIn("/BRK-B?", alerts.yahoo_url("BRK.B"))

    def test_spark_keeps_hyphenated_nse_symbols(self):
        with open(SPARK, encoding="utf-8") as fh:
            got = scan.parse_spark(fh.read())
        self.assertIn("BAJAJ-AUTO.NS", got)
        self.assertNotIn("BAJAJ.AUTO.NS", got)


class Clock(unittest.TestCase):
    def tearDown(self):
        for m in SCRIPTS:
            m.set_market(False)

    def test_ist_is_utc_plus_five_thirty_all_year(self):
        for m in SCRIPTS:
            m.set_market(True)
            for utc in (datetime.datetime(2026, 1, 15, 3, 45), datetime.datetime(2026, 7, 15, 3, 45)):
                self.assertEqual(m.to_eastern(utc).time(), datetime.time(9, 15), m.__name__)
            self.assertEqual(m.parse_now("2026-10-19 09:15"), datetime.datetime(2026, 10, 19, 3, 45), m.__name__)
            m.set_market(False)
            self.assertEqual(m.parse_now("2026-10-19 09:30"), datetime.datetime(2026, 10, 19, 13, 30), m.__name__)

    def test_session_is_0915_to_1530_with_nse_holidays(self):
        for m in (entry, exitp, alerts, scan):
            m.set_market(True)
            self.assertEqual(m.session(datetime.date(2026, 10, 19)), (datetime.time(9, 15), datetime.time(15, 30)))
            self.assertIsNone(m.session(datetime.date(2026, 10, 20)), m.__name__)      # Dussehra
            self.assertIsNone(m.session(datetime.date(2026, 11, 10)), m.__name__)      # Diwali-Balipratipada
            self.assertIsNotNone(m.session(datetime.date(2026, 11, 26)), m.__name__)   # Thanksgiving: NSE is open
            self.assertEqual(m.session(datetime.date(2026, 11, 27))[1], datetime.time(15, 30))   # no 1 p.m. close
            m.set_market(False)
            self.assertIsNone(m.session(datetime.date(2026, 11, 26)), m.__name__)
            self.assertEqual(m.session(datetime.date(2026, 10, 19)), (datetime.time(9, 30), datetime.time(16, 0)))

    def test_nse_holiday_list_matches_nse(self):
        self.assertEqual(len(entry.NSE_HOLIDAYS), 20)
        self.assertEqual(entry.NSE_HOLIDAYS["2026-10-20"], "Dussehra")
        for m in (exitp, tm, size, risk, ticket, alerts, scan):
            self.assertEqual(m.NSE_HOLIDAYS, entry.NSE_HOLIDAYS, m.__name__)

    def test_alerts_clock(self):
        code, out, _ = run(alerts, ["clock", "--nse", "--now", "2026-10-19 09:10"])
        self.assertEqual(code, 1)
        self.assertIn("IST 2026-10-19 09:10 (Monday): NSE closed, before the open.", out)
        self.assertIn("Today's session: 09:15 to 15:30.", out)
        code, out, _ = run(alerts, ["clock", "--nse", "--now", "2026-10-20 11:00"])
        self.assertIn("NSE holiday: Dussehra", out)
        self.assertIn("Next open: 2026-10-21 09:15 IST.", out)
        code, out, _ = run(alerts, ["clock", "--now", "2026-10-19 10:00"])
        self.assertIn("New York 2026-10-19 10:00 (Monday): NYSE OPEN", out)


class Chain(InTmp):
    """scanner -> entry -> exit -> time machine -> budget -> risk -> broker -> alerts, on RELIANCE.NS."""

    def test_scanner_orb_finds_the_eight_nifty_breakouts(self):
        code, out, err = run(scan, ["orb", "--offline", NIFTY, "--now", "2026-10-19 10:15", "--min-price", "0",
                                    "--no-write"])
        self.assertEqual(code, 0, err)
        self.assertIn("10:15 AM IST: 15-minute range (9:15 to 9:30 AM)", out)
        self.assertIn("8 of 50 charts closed above their opening-range high", out)
        self.assertIn("RELIANCE.NS  %s1,227.80  range %s1,207.30 to %s1,223.40" % (RUPEE, RUPEE, RUPEE), out)
        self.assertNotIn("$", out)

    def test_scanner_sends_a_gappy_spark_chart_to_stage_2(self):
        # Yahoo's spark drops a few 5-minute bars of most .NS charts that the v8 chart has
        full, _ = scan.load_offline(NIFTY)
        drop = int(datetime.datetime(2026, 10, 19, 3, 50, tzinfo=datetime.timezone.utc).timestamp())  # 09:20 IST
        gappy = {}
        for k, s in full.items():
            keep = [i for i, t in enumerate(s["t"]) if t != drop]
            gappy[k] = {f: ([v[i] for i in keep] if isinstance(v, list) and len(v) == len(s["t"]) else v)
                        for f, v in s.items()}
        day = datetime.date(2026, 10, 19)
        scan.set_market(True)
        try:
            cut = datetime.datetime(2026, 10, 19, 10, 15)
            hits, counts, failed = scan.scan_orb(gappy, sorted(full), day, cut, 15, confirm=lambda sym: full[sym])
            self.assertEqual(counts["unusable"], 0)
            self.assertEqual(len(hits), 8)
            hits, counts, failed = scan.scan_orb(gappy, sorted(full), day, cut, 15, confirm=lambda sym: gappy[sym])
            self.assertEqual(hits, [])                       # stage 2 still needs every bar
            self.assertEqual(len(failed), counts["candidates"])
        finally:
            scan.set_market(False)

    def test_scanner_refuses_a_mixed_list(self):
        code, _, err = run(scan, ["daily", "--symbols", "RELIANCE.NS,AAPL", "--offline", SPARK, "--no-write"])
        self.assertEqual(code, 1)
        self.assertIn("mixes NSE (.NS) and US tickers", err)

    def test_scanner_entry_cutoff_is_before_1515(self):
        self.write("trader/config.json", {"no_entries_after": "15:25"})
        code, _, err = run(scan, ["orb", "--offline", NIFTY, "--now", "2026-10-19 15:16", "--no-write"])
        self.assertEqual(code, 1)
        self.assertIn("It is 3:16 PM IST, after 15:14", err)

    def test_entry_triggers_at_0950_ist_in_rupees(self):
        code, out, _ = run(entry, ["check", "RELIANCE.NS", "--now", "2026-10-19 10:15", "--offline", REL])
        self.assertEqual(code, 0)
        self.assertIn("RELIANCE.NS  Mon 2026-10-19 10:15 IST", out)
        self.assertIn("Opening range 9:15-9:30: high %s1223.40, low %s1207.30" % (RUPEE, RUPEE), out)
        self.assertIn("TRIGGERED 9:50 AM at %s1227.80" % RUPEE, out)
        self.assertNotIn("$", out)

    def test_entry_on_an_nse_holiday(self):
        code, out, _ = run(entry, ["check", "RELIANCE.NS", "--now", "2026-10-20 10:15", "--offline", REL])
        self.assertEqual(code, 1)
        self.assertIn("the NSE is closed today (NSE holiday: Dussehra)", out)
        self.assertIn("Next open: 2026-10-21 09:15 IST.", out)

    def test_entry_expires_by_1515_whatever_the_config(self):
        self.write("trader/config.json", {"no_entries_after": "15:25"})
        code, out, _ = run(entry, ["check", "RELIANCE.NS", "--now", "2026-10-19 15:20", "--offline", REL,
                                   "--setup", "level", "--level", "1300"])
        self.assertEqual(code, 1)
        self.assertIn("EXPIRED  no close above %s1300.00 by 15:15" % RUPEE, out)

    def test_exit_plan_is_flat_by_1515_ist(self):
        plan, out = self.plan()
        self.assertEqual(plan["symbol"], "RELIANCE.NS")
        self.assertEqual((plan["entry"], plan["stop"], plan["target"]), (1227.8, 1215.35, 1240.25))
        self.assertEqual(plan["flat_by"], "15:15")
        self.assertIn("Flat by       15:15 IST", out)
        self.assertIn("Entry         %s1,227.80" % RUPEE, out)
        self.assertNotIn("$", out + json.dumps(plan))

    def test_exit_caps_a_later_flat_by(self):
        self.write("trader/config.json", {"flat_by": "15:40"})
        plan, out = self.plan()
        self.assertEqual(plan["flat_by"], "15:15")
        self.assertIn("your config's 15:40 is after 15:15 IST", out)
        code, _, err = run(exitp, ["plan", "--now", "2026-10-19 09:50", "--flat-by", "15:20"])
        self.assertEqual(code, 1)
        self.assertIn("every NSE day trade is closed by 15:15", err)

    def test_time_machine_replays_to_1515(self):
        self.plan()
        code, out, err = run(tm, ["run", "--offline", REL, "--now", "2026-10-19 09:50", "--replays", "2000"])
        self.assertEqual(code, 0, err)
        self.assertIn("9:50 AM to 3:15 PM (65 five-minute bars)", out)
        self.assertIn("over its last 55 full sessions (2026-07-29 to 2026-10-16)", out)
        self.assertIn("entry %s1227.80" % RUPEE, out)
        self.assertNotIn("2026-10-20", out)   # Dussehra is not a session

    def test_time_machine_nets_out_the_charges(self):
        self.plan()
        code, out, err = run(tm, ["run", "--offline", REL, "--now", "2026-10-19 09:50", "--qty", "40"])
        self.assertEqual(code, 0, err)
        self.assertIn("Average R: +0.027", out)
        self.assertIn("Average R after charges: -0.103, for 40 shares (--qty)", out)
        self.assertIn("%s64.63 (brokerage %s40.00" % (RUPEE, RUPEE), out)
        self.assertIn("After charges the average R is -0.103", out)
        self.assertIn("Average R +0.054. After charges -0.076.", out)
        self.write("trader/config.json", {"max_loss_per_trade_usd": 1000, "charges_broker": "zerodha"})
        code, out, err = run(tm, ["run", "--offline", REL, "--now", "2026-10-19 09:50"])
        self.assertIn("for 80 shares (%s1,000 of risk at the stop, your max loss per trade)" % RUPEE, out)
        self.assertIn("Zerodha's rates", out)

    def test_charges(self):
        ch = size.nse_charges(30 * 1227.80, 30 * 1215.35)
        self.assertEqual((ch["brokerage"], ch["stt"], ch["stamp"], ch["gst"], ch["total"]),
                         (40.0, 9.12, 1.11, 7.62, 60.16))
        self.assertEqual(size.nse_charges(2000, 2000)["brokerage"], 10.0)     # Rs 5 floor an order (0.1 % = 2)
        self.assertEqual(size.nse_charges(10000, 10000, "zerodha")["brokerage"], 6.0)   # 0.03 %
        self.assertEqual(size.nse_charges(10000, 10000, "none")["brokerage"], 0.0)
        for m in (risk, ticket, tm):   # the same block in every script that counts charges
            self.assertEqual(m.nse_charges(30 * 1227.80, 30 * 1215.35), ch, m.__name__)
        with self.assertRaises(ValueError):
            size.charges_broker({"charges_broker": "robinhood"})

    def test_max_loss_includes_charges_when_it_binds(self):
        self.plan()
        self.write("trader/config.json", {"budget": 500000, "max_loss_per_trade_usd": 500, "max_order_usd": 100000})
        code, out, err = run(size, ["--now", "2026-10-19 09:50"])
        self.assertEqual(code, 0, err)
        # 40 shares would risk 498.00 at the stop, but 498.00 + 64.48 charges is over 500: 35 fit
        self.assertIn("Size: 35 shares", out)
        self.assertIn("max loss, charges included", out)
        self.write("trader/config.json", {"budget": 500000, "max_loss_per_trade_usd": 20, "max_order_usd": 100000})
        code, out, err = run(size, ["--now", "2026-10-19 09:50"])
        self.assertIn("plus about %s" % RUPEE, out + err)

    def test_us_trades_have_no_charges(self):
        size.set_market(False)
        s = size.size_trade({"symbol": "TSLA", "entry": 360, "stop": 358, "target": 364}, {"budget": 5000,
                            "max_loss_per_trade_usd": 50})
        self.assertIsNone(s["charges"])
        self.assertEqual(s["max_loss"], s["loss_at_stop"])

    def test_budget_risk_broker_in_rupees(self):
        self.plan()
        self.write("trader/config.json", {"budget": 50000, "max_loss_per_trade_usd": 500, "max_order_usd": 40000,
                                          "max_daily_loss_usd": 1500, "flat_by": "15:55"})
        code, out, err = run(size, ["--now", "2026-10-19 09:50", "--write"])
        self.assertEqual(code, 0, err)
        self.assertIn("Size: 30 shares of RELIANCE.NS = %s36,834 at %s1227.80" % (RUPEE, RUPEE), out)
        self.assertIn("Flat by 15:15 IST", out)
        # Groww's charges for 30 shares in at 1227.80 and out at the stop 1215.35: 2 x Rs 20 brokerage,
        # STT 9.12, exchange 2.18, SEBI 0.07, IPFT 0.07, stamp 1.11, GST 7.62
        self.assertIn("Charges for the round trip at the stop: %s60.16 (brokerage %s40.00, STT %s9.12"
                      % (RUPEE, RUPEE, RUPEE), out)
        self.assertIn("Max loss with charges: %s373.50 + %s60.16 = %s433.66" % (RUPEE, RUPEE, RUPEE), out)
        with open("trader/orders.json", encoding="utf-8") as fh:
            order = json.load(fh)["orders"][0]
        self.assertEqual(order["symbol"], "RELIANCE.NS")
        self.assertEqual(order["stop_loss_stop_price"], "1215.35")   # order fields stay plain numbers
        self.assertEqual(order["plan"]["flat_by"], "15:15")

        code, out, _ = run(risk, ["--now", "2026-10-19 09:50"])
        self.assertEqual(code, 0, out)
        self.assertIn("max loss %s433.66 with charges (limit %s500)" % (RUPEE, RUPEE), out)
        self.assertIn("at 2026-10-19 09:50 IST", out)
        self.assertNotIn("$", out)
        for when, why in (("2026-10-19 09:20", "no new entries before 09:30 IST"),
                          ("2026-10-19 15:15", "no new entries at or after 15:15 IST"),
                          ("2026-10-20 10:00", "NSE holiday: Dussehra")):
            code, out, _ = run(risk, ["--now", when, "--no-write"])
            self.assertEqual(code, 1, when)
            self.assertIn(why, out)

        run(risk, ["--now", "2026-10-19 09:50"])
        code, out, _ = run(ticket, ["show", "--now", "2026-10-19 09:51"])
        self.assertIn("max loss about %s433.66 with charges if the stop fills at %s1215.35" % (RUPEE, RUPEE), out)
        self.assertIn("ORDER 1 of 1, NSE, Groww (you place it in the Groww app)", out)
        self.assertIn("1. BUY 30 RELIANCE on NSE, Intraday (MIS), Market.", out)
        self.assertIn("2. Once it fills: SELL 30 RELIANCE, Intraday, Stop loss (SL-M), trigger %s1215.35." % RUPEE, out)
        self.assertIn("3. And SELL 30 RELIANCE, Intraday, Limit %s1240.25 (the target)." % RUPEE, out)
        self.assertNotIn("waiting for your yes", out)
        self.assertNotIn("place_stock_order with exactly", out)
        code, _, err = run(ticket, ["approve", "--index", "1", "--reply", "yes", "--now", "2026-10-19 09:51"])
        self.assertEqual(code, 1)
        self.assertIn("Alpaca does not trade NSE", err)
        code, out, _ = run(ticket, ["fill", "--symbol", "RELIANCE.NS", "--side", "buy", "--qty", "30",
                                    "--price", "1227.90", "--now", "2026-10-19 09:52"])
        self.assertEqual(code, 0)
        self.assertIn("at %s1,227.90 on 2026-10-19" % RUPEE, out)
        with open("trader/state/broker.json", encoding="utf-8") as fh:
            self.assertIn("+05:30", fh.read())
        code, out, _ = run(ticket, ["flatten", "--symbol", "RELIANCE.NS", "--now", "2026-10-19 15:10"])
        self.assertIn("(flat by 15:15 IST)", out)

    def test_alerts_ring_on_the_ist_clock(self):
        self.plan()
        run(alerts, ["add", "--from-plan"])
        with open("trader/alerts.json", encoding="utf-8") as fh:
            rules = json.load(fh)["rules"]
        self.assertEqual([r for r in rules if r["type"] == "time"][0]["at"], "15:15")
        code, out, _ = run(alerts, ["check", "--now", "2026-10-19 12:05", "--offline", NSE])
        self.assertEqual(code, 0)
        self.assertIn("NSE OPEN (2026-10-19 12:05 IST", out)
        self.assertIn("RELIANCE.NS is %s1170.50: at or below your stop %s1215.35" % (RUPEE, RUPEE), out)
        code, out, _ = run(alerts, ["check", "--now", "2026-10-19 15:14", "--offline", NSE])
        self.assertNotIn("Flat by close", out)
        code, out, _ = run(alerts, ["check", "--now", "2026-10-19 15:15", "--offline", NSE])
        self.assertIn("Flat by close: it is 15:15 IST (set for 15:15)", out)

    def test_alerts_quote_in_rupees(self):
        code, out, _ = run(alerts, ["quote", "RELIANCE.NS", "--offline", NSE])
        self.assertEqual(code, 0)
        self.assertIn("RELIANCE.NS %s1170.50 (-1.18%% vs prev close %s1184.50)" % (RUPEE, RUPEE), out)
        code, out, _ = run(alerts, ["quote", "RELIANCE.NS", "--source", "stooq", "--offline", NSE])
        self.assertIn("Stooq has no NSE quotes", out)


GROWW = os.path.join(NSE, "groww")
groww = load("trader-broker", "groww")


class Groww(InTmp):
    """Real answers from the Groww connector, saved by Claude, turned into the skills' own files."""

    def test_prices_keep_nse_quotes_as_ns_symbols(self):
        code, out, err = run(groww, ["prices", os.path.join(GROWW, "ltp.json"), "--symbols", "RELIANCE.NS,M&M.NS"])
        self.assertEqual(code, 0, err)
        with open("trader/prices.json", encoding="utf-8") as fh:
            doc = json.load(fh)
        self.assertEqual(doc["prices"], {"RELIANCE.NS": 1349.1, "M&M.NS": 3428.2})   # BSE and look-alikes left out
        self.assertEqual(doc["detail"]["RELIANCE.NS"]["time"], "2026-12-02T19:56:28Z")   # 01:26:28 IST
        self.assertEqual(doc["source"], "groww")
        p, t, fresh = size.fresh_price(doc, "RELIANCE.NS", datetime.datetime(2026, 12, 2, 20, 0))
        self.assertEqual((p, fresh), (1349.1, True))

    def test_account_cash_and_positions(self):
        code, out, err = run(groww, ["account", os.path.join(GROWW, "margin-empty.json"), "--positions",
                                     os.path.join(GROWW, "positions-empty.json")])
        self.assertEqual(code, 0, err)
        self.assertIn("Groww cash %s0.00" % RUPEE, out)
        self.assertIn("size every trade to 0 shares", out)
        with open("trader/portfolio.json", encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["positions"], [])
        rows = groww.groww_positions({"positions": [
            {"trading_symbol": "M&M", "exchange": "NSE", "product": "MIS", "quantity": 10, "credit_quantity": 10,
             "credit_price": 3391.6, "debit_quantity": 0, "debit_price": 0, "net_price": 3391.6},
            {"trading_symbol": "500520", "exchange": "BSE", "quantity": 5}]})
        self.assertEqual([(r["ticker"], r["shares"], r["price"]) for r in rows], [("M&M.NS", 10, 3391.6)])

    def test_candles_become_a_chart_the_entry_timer_reads(self):
        code, out, err = run(groww, ["candles", "RELIANCE.NS", os.path.join(GROWW, "candles-RELIANCE.NS-2026-12-02.json")])
        self.assertEqual(code, 0, err)
        self.assertIn("Wrote 72 Groww 5-minute bars for RELIANCE.NS, 2026-12-02 09:15 to 2026-12-02 15:10 IST", out)
        code, out, err = run(entry, ["check", "RELIANCE.NS", "--now", "2026-12-02 15:00", "--offline",
                                     "trader/groww/RELIANCE.NS.json"])
        self.assertIn("(Groww, the exchange's candles)", out)
        self.assertIn("Opening range 9:15-9:30: high %s1368.00, low %s1347.40 (3 of 3 bars)" % (RUPEE, RUPEE), out)
        self.assertIn("EXPIRED", out)

    def test_fill_reads_grows_average_price(self):
        pos = {"result": {"positions": [{"trading_symbol": "RELIANCE", "exchange": "NSE", "product": "MIS",
                                         "quantity": 30, "credit_quantity": 30, "credit_price": 1227.9,
                                         "debit_quantity": 0, "debit_price": 0, "net_price": 1227.9}]}}
        self.write("pos.json", pos)
        code, out, err = run(groww, ["fill", "RELIANCE.NS", "pos.json"])
        self.assertEqual(code, 0, err)
        self.assertIn("fill --symbol RELIANCE.NS --side buy --qty 30 --price 1227.90", out)
        code, _, err = run(groww, ["fill", "RELIANCE.NS", "pos.json", "--side", "sell"])
        self.assertEqual(code, 1)
        self.assertIn("no sell fill", err)


class Others(InTmp):
    def test_news_prints_ist_and_rupees_and_skips_sec(self):
        code, out, err = run(news, ["--tickers", "RELIANCE.NS", "--offline", os.path.join(NSE, "news"),
                                    "--now", "2026-10-23T06:30:00Z", "--dry-run", "--hours", "72"])
        self.assertEqual(code, 0, err)
        self.assertIn("RELIANCE.NS %s1,169.90 -1.23%% vs yesterday's close %s1,184.50 at 11:31 IST" % (RUPEE, RUPEE), out)
        self.assertIn("2026-10-23 10:45 IST  RELIANCE.NS", out)
        self.assertIn("Checked 2026-10-23 12:00 IST.", out)
        self.assertNotIn("SEC", out)

    def test_analyst_says_why_there_is_no_sec_data(self):
        code, _, err = run(facts, ["RELIANCE.NS"])
        self.assertEqual(code, 2)
        self.assertIn("RELIANCE.NS is an NSE (India) stock", err)

    def test_us_rules_come_back_after_an_nse_run(self):
        run(entry, ["check", "RELIANCE.NS", "--now", "2026-10-19 10:15", "--offline", REL])
        self.assertEqual(entry.MARKET, "NSE")
        code, out, _ = run(entry, ["check", "TSLA", "--now", "2026-10-19 10:15", "--offline",
                                   os.path.join(FIX, "trader-entry", "TSLA-2026-10-19-5m.json")])
        self.assertIn("TSLA  Mon 2026-10-19 10:15 ET", out)
        self.assertIn("TRIGGERED 10:15 AM at $364.18", out)
        self.assertEqual(entry.MARKET, "US")
        self.assertEqual(entry.OPEN, datetime.time(9, 30))


if __name__ == "__main__":
    unittest.main()
