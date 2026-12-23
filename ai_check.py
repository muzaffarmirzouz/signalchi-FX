"""
Claude tahlil qatlami: signal yuborilishidan oldin Claude uni yuqori taymfreym trendi bilan
tekshiradi va qisqa xulosa beradi: TASDIQ yoki KUCHSIZ + bir qator sabab + ishonch (%).

Faqat matnli tahlil. Hech qanday savdo ochilmaydi, broker bilan aloqa yo'q.
Claude javob bermasa, xato bo'lsa yoki vaqt tugasa — `review` None qaytaradi va
signal odatdagidek (belgisiz) yuboriladi. Signal hech qachon to'xtab qolmaydi.

Railway Variables:
  ANTHROPIC_API_KEY - Claude API kaliti (console.anthropic.com). Bo'lmasa tahlil o'chiq.
  AI_CHECK          - "on" (standart, kalit bo'lsa) | "off"
  AI_MODEL          - model nomi, standart "claude-opus-5-6"
  AI_EFFORT         - low (standart) | medium | high
  AI_TIMEOUT        - Claude javobini necha soniya kutish, standart 15
  AI_TFS            - Claude'ga beriladigan taymfreymlar, standart "15m,1h,4h"
  AI_CANDLES        - har bir taymfreymdan nechta oxirgi sham, standart 30
  AI_FALLBACKS      - "default" (standart: Claude rad etsa server boshqa modelda qayta urinadi) | "off"
  AI_SHOW           - "off" (standart: xulosa signal xabarida ko'rinmaydi, faqat hisobotda) | "on"
"""
import asyncio
import json
import logging
import os
import time

log = logging.getLogger("zona-bot.ai")

AI_MODEL = os.environ.get("AI_MODEL", "claude-opus-5-6").strip()
AI_EFFORT = os.environ.get("AI_EFFORT", "low").strip().lower()
AI_TIMEOUT = float(os.environ.get("AI_TIMEOUT", 15))
AI_TFS = [t.strip().lower() for t in os.environ.get("AI_TFS", "15m,1h,4h").split(",") if t.strip()]
AI_CANDLES = int(os.environ.get("AI_CANDLES", 30))
AI_FALLBACKS = os.environ.get("AI_FALLBACKS", "default").strip().lower()
# Xulosa signal xabarida ko'rinsinmi. Standart: yo'q — faqat kunlik hisobotda "Claude tasdiqlagan" qatori.
SHOW_IN_SIGNAL = os.environ.get("AI_SHOW", "off").strip().lower() in ("on", "1", "true", "yes")

VERDICTS = ("TASDIQ", "KUCHSIZ")

SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": list(VERDICTS)},
        "sabab": {"type": "string"},
        "ishonch": {"type": "integer"},
    },
    "required": ["verdict", "sabab", "ishonch"],
    "additionalProperties": False,
}

SYSTEM = (
    "Sen oltin (XAUUSD) va kripto signallarini tekshiradigan tajribali texnik tahlilchisan. "
    "Senga bitta savdo signali (yo'nalish, kirish, SL, TP) va bir nechta taymfreymdagi oxirgi "
    "shamlar beriladi. Vazifang: signal yuqori taymfreym trendi va yaqin tuzilma "
    "(qarshilik/qo'llab-quvvatlash, momentum) bilan mos keladimi — shuni baholash.\n"
    "- TASDIQ: signal yo'nalishi yuqori taymfreym trendi bilan bir tomonda yoki tuzilma uni aniq qo'llaydi.\n"
    "- KUCHSIZ: signal trendga qarshi, narx kuchli darajaga taqalib turibdi, TP yo'lida jiddiy to'siq bor "
    "yoki bozor aniq yo'nalishsiz.\n"
    "Javobing qisqa bo'lsin. `sabab` — o'zbek tilida (lotin), bitta qisqa gap, 120 belgidan oshmasin, "
    "savdoni bilmaydigan oddiy odam tushunadigan so'zlar bilan. Texnik atamalarni yozma (EMA, RSI, ATR, "
    "breakout, momentum, taymfreym kabi). Masalan: \"Narx kun bo'yi o'syapti, BUY shu yo'nalishda\" yoki "
    "\"Narx pastga ketyapti, BUY unga qarshi\". `ishonch` — 0 dan 100 gacha butun son. "
    "Sham ma'lumotlari Bitget/Binance'dan, broker narxidan bir necha punkt farq qilishi mumkin — "
    "nisbiy tuzilmaga qara. Bu faqat tahlil, savdo maslahati yoki buyruq emas."
)


def enabled() -> bool:
    if os.environ.get("AI_CHECK", "on").strip().lower() in ("off", "0", "false", "no"):
        return False
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


_client = None


def get_client():
    """AsyncAnthropic mijozi (bir marta yaratiladi). SDK o'rnatilmagan bo'lsa None."""
    global _client
    if _client is None:
        try:
            import anthropic
        except ImportError:
            log.warning("anthropic paketi o'rnatilmagan — Claude tahlili o'chiq")
            return None
        _client = anthropic.AsyncAnthropic(timeout=AI_TIMEOUT, max_retries=1)
    return _client


def _num(x) -> str:
    return f"{x:.2f}" if abs(x) < 100000 else f"{x:.0f}"


def candles_block(tf: str, candles: list) -> str:
    rows = candles[-AI_CANDLES:]
    lines = [f"[{tf}] {len(rows)} ta sham (UTC vaqt, ochilish yuqori past yopilish):"]
    for c in rows:
        t = time.strftime("%m-%d %H:%M", time.gmtime(c["t"]))
        lines.append(f"{t} {_num(c['o'])} {_num(c['h'])} {_num(c['l'])} {_num(c['c'])}")
    return "\n".join(lines)


def build_prompt(sig: dict, candles: dict) -> str:
    """sig: {symbol, side, entry, sl, tp, price, strong, source, setup, reason}."""
    head = [
        "SIGNAL:",
        f"Juftlik: {sig['symbol']}",
        f"Yo'nalish: {sig['side']}",
        f"Hozirgi broker narxi: {_num(sig['price'])}",
        f"Kirish: {_num(sig['entry'])}" + (" (kutiladigan, narx shu darajaga qaytishi kerak)" if sig.get("pending") else ""),
        f"SL: {_num(sig['sl'])}",
        f"TP: {_num(sig['tp'])}",
        f"Manba: {sig.get('source', '')}",
    ]
    if sig.get("strong"):
        head.append("Indikator buni KUCHLI signal deb belgilagan (strelka + sariq nuqta).")
    if sig.get("setup"):
        head.append(f"Setap: {sig['setup']}")
    if sig.get("reason"):
        head.append(f"Strategiya izohi: {sig['reason']}")
    blocks = [candles_block(tf, cs) for tf, cs in candles.items() if cs]
    if not blocks:
        blocks = ["Sham ma'lumoti yo'q — faqat signal raqamlariga qarab bahola va ishonchni past qo'y."]
    return "\n".join(head) + "\n\n" + "\n\n".join(blocks)


def parse_verdict(text: str):
    """Claude'ning JSON javobini tekshiradi. Yaroqsiz bo'lsa None."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    verdict = str(data.get("verdict", "")).upper()
    if verdict not in VERDICTS:
        return None
    reason = " ".join(str(data.get("sabab", "")).split())[:200]
    try:
        conf = max(0, min(100, int(data.get("ishonch"))))
    except (TypeError, ValueError):
        conf = None
    return {"verdict": verdict, "reason": reason, "confidence": conf}


async def _ask(client, prompt: str):
    kwargs = dict(
        model=AI_MODEL,
        max_tokens=4000,
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": AI_EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    if AI_FALLBACKS == "default":
        resp = await client.beta.messages.create(betas=["server-side-fallback-2026-07-01"],
                                                 fallbacks="default", **kwargs)
    else:
        resp = await client.messages.create(**kwargs)
    if resp.stop_reason != "end_turn":
        log.warning("Claude tahlili ishlatilmadi: stop_reason=%s", resp.stop_reason)
        return None
    text = next((b.text for b in reversed(resp.content) if getattr(b, "type", "") == "text"), "")
    return parse_verdict(text)


async def review(sig: dict, fetch_candles) -> "dict | None":
    """Signalni Claude'ga tekshirtiradi. Har qanday xato/vaqt tugashi -> None (signal belgisiz ketadi).
    fetch_candles(symbol, tf, limit) — botning sham funksiyasi."""
    if not enabled():
        return None
    client = get_client()
    if client is None:
        return None

    async def work():
        candles = {}
        results = await asyncio.gather(*(fetch_candles(sig["symbol"], tf, AI_CANDLES + 5) for tf in AI_TFS),
                                       return_exceptions=True)
        for tf, res in zip(AI_TFS, results):
            if isinstance(res, Exception):
                log.info("Claude tahlili: %s %s shamlari olinmadi: %s", sig["symbol"], tf, res)
                continue
            candles[tf] = res
        return await _ask(client, build_prompt(sig, candles))

    started = time.time()
    try:
        v = await asyncio.wait_for(work(), timeout=AI_TIMEOUT)
    except asyncio.TimeoutError:
        log.warning("Claude tahlili %.0fs ichida kelmadi — signal belgisiz ketadi", AI_TIMEOUT)
        return None
    except asyncio.CancelledError:
        raise
    except Exception as e:  # API xatosi, tarmoq, kalit noto'g'ri va h.k.
        log.warning("Claude tahlili xato (%s): %s — signal belgisiz ketadi", type(e).__name__, e)
        return None
    if v:
        log.info("Claude tahlili %s %s: %s %s%% (%.1fs)", sig["symbol"], sig["side"], v["verdict"],
                 v["confidence"], time.time() - started)
    return v


def verdict_lines(v, esc=lambda s: s) -> list:
    """Signal xabariga qo'shiladigan qatorlar. v None bo'lsa — bo'sh ro'yxat."""
    if not v:
        return []
    conf = f" ({v['confidence']}%)" if v.get("confidence") is not None else ""
    head = ("✅ <b>ishonchli signal</b>" if v["verdict"] == "TASDIQ"
            else "⚠️ <b>ehtiyot bo'ling, signal kuchsiz</b>")
    lines = [f"🧠 Claude: {head}{conf}"]
    if v.get("reason"):
        lines.append(f"💬 {esc(v['reason'])}")
    return lines
