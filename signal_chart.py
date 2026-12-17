"""Draws the chart picture that goes under a signal alert."""
import io
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 720
BG, GRID, TEXT, DIM, GOLD = (7, 9, 13), (26, 32, 43), (233, 228, 214), (143, 154, 171), (217, 178, 95)
UP, DOWN = (79, 209, 139), (255, 107, 107)

def _font(size):
    try: return ImageFont.load_default(size=size)
    except TypeError: return ImageFont.load_default()

def render(sig, candles):
    bars = [b for b in (candles or [])][-72:]
    if len(bars) < 20: return None
    levels = [("TP2", float(sig["tp2"]), UP), ("TP1", float(sig["tp1"]), UP), ("ENTRY", float(sig["entry"]), GOLD), ("SL", float(sig["sl"]), DOWN)]
    lo = min(min(b["low"] for b in bars), min(p for _, p, _ in levels)); hi = max(max(b["high"] for b in bars), max(p for _, p, _ in levels))
    pad = (hi - lo) * .08 or 1; lo -= pad; hi += pad
    img = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(img, "RGBA")
    x0, x1, y0, y1 = 36, W - 205, 112, H - 46
    y = lambda p: y1 - (p - lo) / (hi - lo) * (y1 - y0)
    for i in range(6):
        gy = y0 + (y1 - y0) * i / 5; d.line((x0, gy, x1, gy), fill=GRID)
    e = float(sig["entry"])
    d.rectangle((x0, min(y(e), y(float(sig["tp2"]))), x1, max(y(e), y(float(sig["tp2"])))), fill=UP + (20,))
    d.rectangle((x0, min(y(e), y(float(sig["sl"]))), x1, max(y(e), y(float(sig["sl"])))), fill=DOWN + (26,))
    step = (x1 - x0 - 60) / len(bars)
    for i, b in enumerate(bars):
        cx = x0 + step * (i + .5); col = UP if b["close"] >= b["open"] else DOWN
        d.line((cx, y(b["high"]), cx, y(b["low"])), fill=col, width=2)
        a, z = sorted((y(b["open"]), y(b["close"])))
        d.rectangle((cx - step * .33, a, cx + step * .33, max(z, a + 1)), fill=col)
    placed = []
    for name, p, col in sorted(levels, key=lambda v: y(v[1])):
        ly = y(p); d.line((x0, ly, x1, ly), fill=col, width=2)
        ty = max(ly - 24, (placed[-1] + 50) if placed else y0 - 30); placed.append(ty)
        d.text((x1 + 16, ty), name, font=_font(19), fill=col)
        d.text((x1 + 16, ty + 21), f"{p:,.2f}", font=_font(24), fill=TEXT)
    buy = sig["side"] == "BUY"
    d.text((36, 26), sig["side"], font=_font(54), fill=UP if buy else DOWN)
    wx = 36 + d.textlength(sig["side"], font=_font(54)) + 20
    d.text((wx, 34), "XAUUSD", font=_font(40), fill=TEXT)
    d.text((wx, 80), "HAZWAY", font=_font(19), fill=GOLD)
    n = sig.get("rating")
    if n:
        label, val = "STRENGTH", f"{n}/10"
        d.text((W - 36 - d.textlength(val, font=_font(58)), 20), val, font=_font(58), fill=UP if n >= 7 else GOLD if n >= 5 else (255, 160, 80))
        d.text((W - 36 - d.textlength(label, font=_font(19)), 84), label, font=_font(19), fill=DIM)
    out = io.BytesIO(); img.save(out, "PNG"); return out.getvalue()
