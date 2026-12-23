"""
Signal grafigi: oxirgi shamlar + Kirish, TP va SL chiziqlari, PNG rasm sifatida.
Faqat matplotlib (Agg). Xato bo'lsa main.py signalni rasmsiz, matn bilan yuboradi.

Railway Variables:
  CHART         - "on" (standart) | "off"
  CHART_CANDLES - grafikdagi shamlar soni, standart 60
"""
import io
import os
import time

CHART_CANDLES = int(os.environ.get("CHART_CANDLES", 60))

UP, DOWN = "#26a69a", "#ef5350"
BG, GRID, TEXT = "#131722", "#2a2e39", "#d1d4dc"
COLORS = {"entry": "#2962ff", "tp": "#26a69a", "sl": "#ef5350"}


def enabled() -> bool:
    return os.environ.get("CHART", "on").strip().lower() not in ("off", "0", "false", "no")


def _fmt(p: float) -> str:
    d = 2 if p >= 100 else 4 if p >= 1 else 8
    return f"{p:,.{d}f}".replace(",", " ")


def render(candles: list, symbol: str, side: str, entry: float, sl: float, tp: float,
           tf: str = "", price: float = None, shift: float = 0.0) -> bytes:
    """candles: [{"t","o","h","l","c"}], eskidan yangiga. shift — sham narxlariga qo'shiladigan farq
    (masalan /tuzat bilan Exness'ga moslash). PNG bayt qaytaradi."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rows = candles[-CHART_CANDLES:]
    if not rows:
        raise ValueError("sham yo'q")
    n = len(rows)
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=120)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)

    width = 0.6
    for i, c in enumerate(rows):
        o, h, l, cl = (c["o"] + shift, c["h"] + shift, c["l"] + shift, c["c"] + shift)
        col = UP if cl >= o else DOWN
        ax.vlines(i, l, h, color=col, linewidth=1)
        ax.add_patch(plt.Rectangle((i - width / 2, min(o, cl)), width, max(abs(cl - o), 1e-9),
                                   facecolor=col, edgecolor=col))

    right = n + max(16, n // 3)  # chiziq yozuvlari shamlarni yopmasligi uchun o'ng tomonda joy
    levels = [("TP", tp, COLORS["tp"]), ("KIRISH", entry, COLORS["entry"]), ("SL", sl, COLORS["sl"])]
    # TP va SL orasidagi zonalar: foyda yashil, zarar qizil
    ax.axhspan(min(entry, tp), max(entry, tp), xmin=0, xmax=1, color=COLORS["tp"], alpha=0.08)
    ax.axhspan(min(entry, sl), max(entry, sl), xmin=0, xmax=1, color=COLORS["sl"], alpha=0.08)
    for name, y, col in levels:
        ax.axhline(y, color=col, linewidth=1.6, linestyle="-" if name == "KIRISH" else "--")
        ax.text(right - 0.3, y, f" {name} {_fmt(y)} ", color="white", fontsize=9, fontweight="bold",
                va="center", ha="right", bbox=dict(boxstyle="round,pad=0.25", facecolor=col, edgecolor=col))
    if price is not None:
        ax.plot([n - 1], [price], marker="o", color="white", markersize=5)

    lows = [c["l"] + shift for c in rows] + [sl, tp, entry]
    highs = [c["h"] + shift for c in rows] + [sl, tp, entry]
    lo, hi = min(lows), max(highs)
    pad = (hi - lo) * 0.06 or 1
    ax.set_ylim(lo - pad, hi + pad)
    ax.set_xlim(-1, right)

    step = max(1, n // 6)
    ticks = list(range(0, n, step))
    ax.set_xticks(ticks)
    ax.set_xticklabels([time.strftime("%H:%M", time.gmtime(rows[i]["t"] + 5 * 3600)) for i in ticks])
    ax.tick_params(colors=TEXT, labelsize=8)
    ax.yaxis.tick_right()
    for s in ax.spines.values():
        s.set_color(GRID)
    ax.grid(color=GRID, linewidth=0.5)
    arrow = "▲ BUY" if side == "BUY" else "▼ SELL"
    ax.set_title(f"{symbol} · {tf} · {arrow}", color=UP if side == "BUY" else DOWN,
                 fontsize=12, fontweight="bold", loc="left")
    ax.text(0.99, 0.01, "Toshkent vaqti", transform=ax.transAxes, color=TEXT, fontsize=7,
            ha="right", va="bottom", alpha=0.6)

    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", facecolor=BG)
    plt.close(fig)
    return buf.getvalue()
