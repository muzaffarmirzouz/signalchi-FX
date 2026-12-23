import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
import main  # noqa: E402
import report  # noqa: E402


def h(result, src=None, auto=False, ai=None, strong=False, pips=0.0):
    return {"result": result, "src": src, "auto": auto, "ai": ai, "strong": strong, "pips": pips,
            "side": "BUY", "symbol": "XAUUSD", "closed": 1000.0}


class CleanupTests(unittest.TestCase):
    def load_from(self, data):
        d = Path(tempfile.mkdtemp())
        f = d / "zones.json"
        if data is not None:
            f.write_text(json.dumps(data), encoding="utf-8")
        with mock.patch.object(main, "ZONES_FILE", f), mock.patch.object(main, "DATA_DIR", d):
            main.load_zones()
            return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None

    def test_old_signals_removed_once_history_kept(self):
        old = {"next_id": 9, "zones": [{"id": 1}], "trades": [{"id": 3, "symbol": "XAUUSD"}, {"id": 4, "symbol": "BTCUSDT"}],
               "pendings": [{"id": 5}], "history": [h("TP")], "offsets": {"XAUUSD": [0.8, "Bitget"]}}
        saved = self.load_from(old)
        self.assertEqual((main.trades, main.pendings), ([], []))
        self.assertEqual(len(main.history), 1)
        self.assertEqual(main.offsets["XAUUSD"], [0.8, "Bitget"])
        self.assertEqual(main.next_id, 9)
        self.assertEqual(saved["cleanup"], main.CLEANUP_TAG)
        self.assertNotIn("zones", saved)

    def test_cleanup_does_not_repeat(self):
        data = {"next_id": 2, "cleanup": main.CLEANUP_TAG, "trades": [{"id": 1, "symbol": "XAUUSD"}], "pendings": [],
                "history": [], "offsets": {}}
        self.load_from(data)
        self.assertEqual(len(main.trades), 1)
        main.trades.clear()


class RemovedFeaturesTests(unittest.TestCase):
    def test_commands_gone(self):
        for c in ("/zona", "/buy", "/sell", "/zonalar", "/ochir", "/tozala"):
            self.assertNotIn(c, main.COMMANDS)
        for c in ("/signallar", "/yopish", "/hisobot", "/avto", "/tahlil", "/tuzat", "/narx", "/mt5"):
            self.assertIn(c, main.COMMANDS)

    def test_webhook_route_gone(self):
        paths = {r.resource.canonical for r in main.create_app().router.routes()}
        self.assertNotIn("/webhook", paths)
        self.assertIn("/indi", paths)
        self.assertIn("/price", paths)


class DailyReportTests(unittest.TestCase):
    def test_all_counts_auto_and_indikator(self):
        entries = [h("TP", auto=True, ai="TASDIQ", pips=100), h("SL", auto=True, ai="KUCHSIZ", pips=-60),
                   h("TP", src="indikator", strong=True, ai="TASDIQ", pips=80), h("SL", src="indikator", pips=-50),
                   h("NOFILL", auto=True)]
        a = report.aggregate(entries)
        self.assertEqual((a["all"]["n"], a["all"]["tp"], a["all"]["sl"]), (4, 2, 2))
        self.assertEqual((a["ai_yes"]["n"], a["ai_yes"]["tp"]), (2, 2))
        self.assertEqual((a["ai_no"]["n"], a["ai_no"]["sl"]), (1, 1))
        self.assertEqual(a["nofill"], 1)

    def test_text(self):
        entries = [h("TP", auto=True, pips=100), h("SL", src="indikator", pips=-50), h("TP", src="indikator", pips=80)]
        text = main.report_text(entries, "Kunlik hisobot — 23.12.2026")
        self.assertIn("Jami signal: <b>3</b> ta", text)
        self.assertIn("Ishladi (TP): <b>2</b>", text)
        self.assertIn("Ishlamadi (SL): <b>1</b>", text)
        self.assertIn("67%", text)

    def test_empty(self):
        self.assertIn("yopilgan signal bo'lmadi", main.report_text([], "Kunlik hisobot"))


class AiVerdictKeptTests(unittest.TestCase):
    def test_trade_and_history_keep_verdict(self):
        main.trades.clear()
        t = main.open_trade({"id": 1, "symbol": "XAUUSD", "side": "BUY", "sl": 4140.0, "tp": 4170.0,
                             "src": "indikator", "ai": "TASDIQ"}, 4150.0, {"1": 5})
        self.assertEqual(t["ai"], "TASDIQ")
        t["result"], t["exit"] = "TP", 4170.0
        main.history.clear()
        main.record_history(t)
        self.assertEqual(main.history[-1]["ai"], "TASDIQ")
        main.trades.clear()
        main.history.clear()


if __name__ == "__main__":
    unittest.main()
