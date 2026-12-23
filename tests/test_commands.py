import asyncio
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
import main  # noqa: E402
from test_chart import candles  # noqa: E402


class MenuTests(unittest.TestCase):
    def test_menu_matches_working_commands(self):
        for item in main.MENU:
            self.assertIn("/" + item["command"], main.COMMANDS, item)
            self.assertLessEqual(len(item["description"]), 256)
        names = {i["command"] for i in main.MENU}
        for old in ("zona", "buy", "sell", "zonalar", "ochir", "tozala"):
            self.assertNotIn(old, names)
        self.assertNotIn("mt5", names)  # menyuda yo'q, lekin buyruq ishlaydi
        self.assertIn("/mt5", main.COMMANDS)

    def test_every_command_answers(self):
        sent = []

        async def fake_send(chat_id, text, reply_to=None):
            sent.append(text)

        async def fake_candles(sym, tf=None, limit=200):
            return candles(120)

        async def fake_prices(syms):
            return {s: 4180.0 for s in syms}

        async def fake_metal_raw(sym):
            return 4179.0, "Bitget"

        main.trades.clear()
        main.pendings.clear()
        with mock.patch.object(main, "send", fake_send), mock.patch.object(main, "fetch_candles", fake_candles), \
                mock.patch.object(main, "fetch_prices", fake_prices), \
                mock.patch.object(main, "fetch_metal_raw", fake_metal_raw), \
                mock.patch.object(main, "save_zones", lambda: None), mock.patch.object(main, "auto_save", lambda: None):
            for cmd, fn in main.COMMANDS.items():
                before = len(sent)
                asyncio.run(fn(1, []))
                self.assertGreater(len(sent), before, f"{cmd} javob bermadi")
            asyncio.run(main.cmd_narx(1, []))
        self.assertIn("XAUUSD", sent[-1])
        self.assertIn("BTCUSDT", sent[-1])


if __name__ == "__main__":
    unittest.main()
