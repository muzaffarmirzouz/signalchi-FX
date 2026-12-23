import asyncio
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
import ai_check  # noqa: E402
import main  # noqa: E402


def candles(n=40, base=4100.0, step=900, t0=1_766_000_000):
    return [{"t": t0 + i * step, "o": base + i, "h": base + i + 2, "l": base + i - 2, "c": base + i + 1, "v": 1.0}
            for i in range(n)]


SIG = {"symbol": "XAUUSD", "side": "BUY", "entry": 4150.0, "sl": 4140.0, "tp": 4170.0, "price": 4150.0,
       "strong": True, "source": "MT4 indikatori (FL03)"}


def fake_response(text, stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=text)])


class FakeMessages:
    def __init__(self, result=None, exc=None, delay=0.0):
        self.result, self.exc, self.delay, self.calls = result, exc, delay, []

    async def create(self, **kw):
        self.calls.append(kw)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.exc:
            raise self.exc
        return self.result


def fake_client(**kw):
    msgs = FakeMessages(**kw)
    return SimpleNamespace(messages=msgs, beta=SimpleNamespace(messages=msgs)), msgs


async def fetch_ok(symbol, tf, limit):
    return candles()


def run(coro):
    return asyncio.run(coro)


class ParseTests(unittest.TestCase):
    def test_valid(self):
        v = ai_check.parse_verdict(json.dumps({"verdict": "TASDIQ", "sabab": " 1h trend  yuqoriga ", "ishonch": 140}))
        self.assertEqual(v, {"verdict": "TASDIQ", "reason": "1h trend yuqoriga", "confidence": 100})

    def test_invalid(self):
        self.assertIsNone(ai_check.parse_verdict("not json"))
        self.assertIsNone(ai_check.parse_verdict(json.dumps({"verdict": "BALKI", "sabab": "x", "ishonch": 5})))
        self.assertIsNone(ai_check.parse_verdict(json.dumps([1, 2])))

    def test_lines(self):
        self.assertEqual(ai_check.verdict_lines(None), [])
        lines = ai_check.verdict_lines({"verdict": "KUCHSIZ", "reason": "<4h> trendga qarshi", "confidence": 40},
                                       main.esc)
        self.assertIn("kuchsiz", lines[0])
        self.assertIn("40%", lines[0])
        self.assertIn("&lt;4h&gt;", lines[1])

    def test_prompt_has_signal_and_candles(self):
        p = ai_check.build_prompt(SIG, {"1h": candles(5), "4h": []})
        self.assertIn("Yo'nalish: BUY", p)
        self.assertIn("KUCHLI", p)
        self.assertIn("[1h] 5 ta sham", p)
        self.assertNotIn("[4h]", p)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test", "AI_CHECK": "on"})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def review_with(self, client, fetch=fetch_ok):
        with mock.patch.object(ai_check, "get_client", return_value=client):
            return run(ai_check.review(SIG, fetch))

    def test_success_uses_schema_and_model(self):
        client, msgs = fake_client(result=fake_response(json.dumps({"verdict": "TASDIQ", "sabab": "ok", "ishonch": 70})))
        v = self.review_with(client)
        self.assertEqual(v["verdict"], "TASDIQ")
        kw = msgs.calls[0]
        self.assertEqual(kw["model"], ai_check.AI_MODEL)
        self.assertEqual(kw["output_config"]["format"]["type"], "json_schema")
        self.assertIn("[15m]", kw["messages"][0]["content"])

    def test_api_error_returns_none(self):
        client, _ = fake_client(exc=RuntimeError("401"))
        self.assertIsNone(self.review_with(client))

    def test_timeout_returns_none(self):
        client, _ = fake_client(result=fake_response("{}"), delay=1.0)
        with mock.patch.object(ai_check, "AI_TIMEOUT", 0.1):
            self.assertIsNone(self.review_with(client))

    def test_refusal_or_schema_failure_returns_none(self):
        for stop in ("refusal", "schema_enforcement_failed", "max_tokens"):
            client, _ = fake_client(result=fake_response("{}", stop=stop))
            self.assertIsNone(self.review_with(client))

    def test_candle_failure_still_asks(self):
        async def fetch_bad(symbol, tf, limit):
            raise ValueError("bitget down")
        client, msgs = fake_client(result=fake_response(json.dumps({"verdict": "KUCHSIZ", "sabab": "x", "ishonch": 20})))
        self.assertEqual(self.review_with(client, fetch_bad)["verdict"], "KUCHSIZ")
        self.assertIn("Sham ma'lumoti yo'q", msgs.calls[0]["messages"][0]["content"])

    def test_disabled_without_key(self):
        client, msgs = fake_client(result=fake_response("{}"))
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}):
            self.assertIsNone(self.review_with(client))
        with mock.patch.dict(os.environ, {"AI_CHECK": "off"}):
            self.assertIsNone(self.review_with(client))
        self.assertEqual(msgs.calls, [])


class IndiSignalTests(unittest.TestCase):
    """Indikator signali: Claude xulosasi xabarga qo'shiladi, xato bo'lsa signal baribir ketadi."""

    def send_indi(self, verdict):
        sent = []

        async def fake_broadcast(text, png, chats):
            sent.append(text)
            return {"1": 10}

        async def no_chart(*a, **k):
            return None

        async def fake_prices(symbols):
            return {"XAUUSD": 4150.0}

        async def fake_review(sig, fetch):
            return verdict

        main.trades.clear()
        main.recent_indi.clear()
        with mock.patch.object(main, "broadcast_signal", fake_broadcast), \
                mock.patch.object(main, "signal_chart", no_chart), \
                mock.patch.object(main, "fetch_prices", fake_prices), \
                mock.patch.object(main, "save_zones", lambda: None), \
                mock.patch.object(main, "test_targets", lambda: ["1"]), \
                mock.patch.object(main.ai_check, "review", fake_review):
            res = run(main.handle_indi_signal({"symbol": "XAUUSD", "side": "BUY", "sl_dist": 10, "tp_dist": 20,
                                               "name": "FL03", "strong": 1, "bar": str(id(verdict))}))
        main.trades.clear()
        return res, sent

    def test_verdict_hidden_by_default_but_recorded(self):
        main.trades.clear()
        res, sent = self.send_indi({"verdict": "KUCHSIZ", "reason": "narx pastga ketyapti", "confidence": 62})
        self.assertEqual(res, "ok")
        self.assertNotIn("Claude", sent[0])
        self.assertNotIn("narx pastga ketyapti", sent[0])

    def test_with_verdict_when_shown(self):
        with mock.patch.object(ai_check, "SHOW_IN_SIGNAL", True):
            res, sent = self.send_indi({"verdict": "TASDIQ", "reason": "4h trend yuqoriga", "confidence": 75})
        self.assertEqual(res, "ok")
        self.assertIn("🧠 Claude", sent[0])
        self.assertIn("ishonchli signal", sent[0])

    def test_without_verdict_still_sent(self):
        res, sent = self.send_indi(None)
        self.assertEqual(res, "ok")
        self.assertEqual(len(sent), 1)
        self.assertNotIn("Claude", sent[0])


if __name__ == "__main__":
    unittest.main()
