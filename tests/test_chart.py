import asyncio
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
import chart  # noqa: E402
import main  # noqa: E402


def candles(n=70, base=4150.0):
    return [{"t": 1_766_000_000 + i * 900, "o": base + i * 0.3, "h": base + i * 0.3 + 1.5,
             "l": base + i * 0.3 - 1.5, "c": base + i * 0.3 + (0.8 if i % 2 else -0.6), "v": 1.0} for i in range(n)]


class RenderTests(unittest.TestCase):
    def test_png(self):
        png = chart.render(candles(), "XAUUSD", "BUY", 4170.0, 4160.0, 4190.0, "15m", 4171.0)
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertGreater(len(png), 5000)

    def test_sell_with_levels_outside_candles(self):
        png = chart.render(candles(10), "BTCUSDT", "SELL", 4300.0, 4400.0, 4000.0, "15m")
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_empty_raises(self):
        with self.assertRaises(ValueError):
            chart.render([], "XAUUSD", "BUY", 1, 0.5, 2)


class SimpleTextTests(unittest.TestCase):
    def test_market_signal(self):
        t = main.simple_signal_text("XAUUSD", "BUY", 4150.0, 4140.0, 4170.0, test=True, strong=True,
                                    ai={"verdict": "TASDIQ", "reason": "trend yuqoriga", "confidence": 70})
        lines = t.splitlines()
        self.assertEqual(lines[0], "🟢 <b>BUY · XAUUSD</b> 💪")
        self.assertIn("Kirish: <b>4 150</b>", t)
        self.assertIn("TP: <b>4 170</b> (+200 pips)", t)
        self.assertIn("SL: <b>4 140</b> (-100 pips)", t.replace("−", "-"))
        self.assertIn("TASDIQLANDI", t)
        self.assertIn("🧪 Test", t)
        self.assertLess(len(t), 1024)  # Telegram rasm izohi chegarasi

    def test_pending_signal(self):
        t = main.pending_text({"symbol": "BTCUSDT", "side": "SELL", "entry": 90000.0, "sl": 90500.0, "tp": 89000.0},
                              89800.0, False)
        self.assertTrue(t.startswith("⏳ 🔴 <b>SELL · BTCUSDT</b> — kutilmoqda"))
        self.assertIn("ko'tarilsa kiriladi", t)
        self.assertNotIn("Test", t)


class SendTests(unittest.TestCase):
    def test_photo_falls_back_to_text(self):
        calls = []

        async def bad_photo(chat_id, png, caption):
            calls.append("photo")
            return None

        async def text(chat_id, t, reply_to=None):
            calls.append("text")
            return 42

        with mock.patch.object(main, "send_photo", bad_photo), mock.patch.object(main, "send", text):
            ids = asyncio.run(main.broadcast_signal("x", b"png", ["1"]))
        self.assertEqual(ids, {"1": 42})
        self.assertEqual(calls, ["photo", "text"])

    def test_no_png_sends_text_only(self):
        async def text(chat_id, t, reply_to=None):
            return 7

        async def photo(*a):
            raise AssertionError("rasm yuborilmasligi kerak")

        with mock.patch.object(main, "send_photo", photo), mock.patch.object(main, "send", text):
            self.assertEqual(asyncio.run(main.broadcast_signal("x", None, ["5"])), {"5": 7})

    def test_chart_failure_returns_none(self):
        async def boom(*a, **k):
            raise ValueError("bitget down")

        with mock.patch.object(main, "fetch_candles", boom):
            self.assertIsNone(asyncio.run(main.signal_chart("XAUUSD", "BUY", 1, 0.5, 2, 1)))

    def test_chart_ok(self):
        async def ok(*a, **k):
            return candles()

        with mock.patch.object(main, "fetch_candles", ok):
            png = asyncio.run(main.signal_chart("XAUUSD", "BUY", 4170.0, 4160.0, 4190.0, 4171.0))
        self.assertTrue(png.startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
