# Roz ke bhav ki image (Instagram post / story / square). Sirf Pillow chahiye (apt install python3-pil).
import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")
SIZES = {"post": (1080, 1350), "story": (1080, 1920), "square": (1080, 1080)}

THEMES = {
    "dark": {"bg1": (13, 10, 6), "bg2": (30, 23, 12), "glow": (120, 88, 20), "card": (255, 255, 255, 14), "cardline": (217, 170, 60, 150),
             "label": (243, 236, 219), "muted": (176, 160, 122), "gold1": (247, 219, 135), "gold2": (196, 144, 40), "title": (250, 244, 228)},
    "ivory": {"bg1": (253, 248, 236), "bg2": (243, 232, 205), "glow": (240, 205, 120), "card": (255, 255, 255, 170), "cardline": (176, 126, 30, 170),
              "label": (58, 40, 14), "muted": (122, 98, 58), "gold1": (190, 134, 22), "gold2": (128, 84, 8), "title": (60, 38, 8)},
}

_cache = {}

def font(name, size, var=None):
    key = (name, size, var)
    if key not in _cache:
        f = ImageFont.truetype(os.path.join(ASSETS, name), size)
        if var is not None:
            try:
                f.set_variation_by_axes([var])
            except Exception:
                pass
        _cache[key] = f
    return _cache[key]

def serif(size, w=700):
    return font("Lora-Variable.ttf", size, w)

def sans(size, w="Medium"):
    return font("Poppins-%s.ttf" % w, size)

def text_w(txt, f, sp=0):
    return sum(f.getlength(c) for c in txt) + sp * max(0, len(txt) - 1)

def vgrad(size, c1, c2):
    w, h = size
    g = Image.linear_gradient("L").resize((w, h))
    return Image.composite(Image.new("RGB", size, c2), Image.new("RGB", size, c1), g)

def draw_text(img, x, y, txt, f, fill, sp=0, anchor="l", grad=None):
    """x,y = baseline-top ke paas (ImageDraw 'la'). anchor l/m/r. grad=(c1,c2) ho to gold-gradient text."""
    w = int(text_w(txt, f, sp)) + 4
    asc, desc = f.getmetrics()
    h = asc + desc + 4
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    cx = 0
    for ch in txt:
        d.text((cx, 0), ch, font=f, fill=255)
        cx += f.getlength(ch) + sp
    if anchor == "m":
        x = x - w // 2
    elif anchor == "r":
        x = x - w
    if grad:
        layer = vgrad((w, h), grad[0], grad[1])
    else:
        layer = Image.new("RGB", (w, h), fill)
    img.paste(layer, (int(x), int(y)), mask)
    return w, h

_logo = {}
def gold_logo(size, c1, c2):
    key = (size, c1, c2)
    if key not in _logo:
        im = Image.open(os.path.join(ASSETS, "logo.png")).convert("RGB")
        r, g, b = im.split()
        mn = ImageChops.darker(ImageChops.darker(r, g), b)
        alpha = ImageChops.invert(mn).point(lambda v: min(255, int(v * 1.35)))
        im = im.resize((size, int(size * im.height / im.width)), Image.LANCZOS)
        alpha = alpha.resize(im.size, Image.LANCZOS)
        layer = vgrad(im.size, c1, c2)
        layer.putalpha(alpha)
        _logo[key] = layer
    return _logo[key]

def diamond_divider(img, cy, w, color):
    d = ImageDraw.Draw(img)
    cx = img.width // 2
    gap = 22
    d.line([(cx - w // 2, cy), (cx - gap, cy)], fill=color, width=2)
    d.line([(cx + gap, cy), (cx + w // 2, cy)], fill=color, width=2)
    d.polygon([(cx, cy - 9), (cx + 9, cy), (cx, cy + 9), (cx - 9, cy)], fill=color)

def chat_icon(img, x, y, size, c1, c2):
    """Simple sone-jaisa chat-bubble icon (WhatsApp ke liye, theme ke rang mein)."""
    S = size * 4
    lay = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(lay)
    d.ellipse([0, 0, S - 1, S - 1 - S // 8], fill=255)
    d.polygon([(S * 0.14, S * 0.95), (S * 0.12, S * 0.62), (S * 0.42, S * 0.80)], fill=255)
    d.ellipse([S * 0.28, S * 0.40, S * 0.40, S * 0.52], fill=0)
    d.ellipse([S * 0.44, S * 0.40, S * 0.56, S * 0.52], fill=0)
    d.ellipse([S * 0.60, S * 0.40, S * 0.72, S * 0.52], fill=0)
    mask = lay.resize((size, size), Image.LANCZOS)
    img.paste(vgrad((size, size), c1, c2), (int(x), int(y)), mask)

def box(img, xy, radius, fill=None, outline=None, width=2):
    """Halki (transparent) card: alag layer par bana kar img par milata hai."""
    x0, y0, x1, y1 = [int(v) for v in xy]
    lay = Image.new("RGBA", (x1 - x0 + 2, y1 - y0 + 2), (0, 0, 0, 0))
    ImageDraw.Draw(lay).rounded_rectangle([0, 0, x1 - x0, y1 - y0], radius=radius, fill=fill, outline=outline, width=width)
    img.alpha_composite(lay, (x0, y0))

def render(fmt, rates, cfg, when, skip_rows=False, rows_out=None, transparent=False):
    """rates: dict g24/j22/j18/silver (float). cfg: theme, heading, note, show_18k, show_silver. when: '11 December 2026 | 10:00 AM'"""
    W, H = SIZES.get(fmt, SIZES["post"])
    k = {"story": 1.0, "post": 0.8, "square": 0.56}.get(fmt, 0.8)
    T = THEMES.get(cfg.get("theme"), THEMES["dark"])
    dark = cfg.get("theme", "dark") != "ivory"
    img = vgrad((W, H), T["bg1"], T["bg2"]).convert("RGB")
    glow = Image.new("RGB", (W // 4, H // 4), (0, 0, 0))
    ImageDraw.Draw(glow).ellipse([W // 4 * 0.1, -H // 4 * 0.25, W // 4 * 0.9, H // 4 * 0.42], fill=T["glow"])
    glow = glow.filter(ImageFilter.GaussianBlur(34)).resize((W, H), Image.LANCZOS)
    if dark:
        img = ImageChops.add(img, glow.point(lambda v: int(v * 0.5)))
    else:
        img = ImageChops.add(img, glow.point(lambda v: int(v * 0.12)))
    img = img.convert("RGBA")
    if transparent:   # reel ke background video ke upar: peeche ka rang hata do, sirf likhai/logo/border rakho
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([26, 26, W - 26, H - 26], radius=26, outline=T["gold2"] + (255,), width=3)
    box(img, [44, 44, W - 44, H - 44], 18, outline=T["gold1"] + (110,), width=1)

    y = int(100 * k)
    lg = gold_logo(int(176 * k), T["gold1"], T["gold2"])
    img.alpha_composite(lg, ((W - lg.width) // 2, y))
    y += lg.height + int(16 * k)
    _, h = draw_text(img, W // 2, y, "SHREE SS JEWELLERS", serif(int(66 * k)), None, sp=int(5 * k), anchor="m", grad=(T["gold1"], T["gold2"]))
    y += h
    if fmt != "square":
        _, h = draw_text(img, W // 2, y, "BIS HALLMARK JEWELLERS  \u00b7  JAORA (M.P.)", sans(int(26 * k)), T["muted"], sp=3, anchor="m")
        y += h + int(18 * k)
    else:
        y += 8
    diamond_divider(img, y, 520, T["gold2"] + (255,))
    y += int(36 * k)

    pf = sans(int(28 * k), "Medium")
    pw = int(text_w(when, pf, 1)) + int(70 * k)
    ph = int(62 * k)
    box(img, [(W - pw) // 2, y, (W + pw) // 2, y + ph], ph // 2, fill=T["card"], outline=T["cardline"])
    m = pf.getmetrics()
    draw_text(img, W // 2, y + (ph - m[0] - m[1]) // 2 + 1, when, pf, T["label"], sp=1, anchor="m")
    y += ph + int(38 * k)

    heading = cfg.get("heading") or "AAJ KA BHAV"
    _, h = draw_text(img, W // 2, y, heading, serif(int(80 * k)), T["title"], sp=int(6 * k), anchor="m")
    y += h + int(16 * k)

    rows = [("Sona 24K", "per 10 gram", rates.get("g24")), ("Jewellery 22K", "per 10 gram", rates.get("j22"))]
    if cfg.get("show_18k", True):
        rows.append(("Jewellery 18K", "per 10 gram", rates.get("j18")))
    if cfg.get("show_silver", True):
        rows.append(("Chandi (Silver)", "per kg", rates.get("silver")))

    note = cfg.get("note") or ""
    footer_h = int((262 if fmt == "square" else 215) * k)
    note_h = int(40 * k) if note else 0
    avail = H - int(70 * k) - footer_h - y - note_h
    gap = int(22 * k)
    ch = int(max(80, min(200, (avail - gap * (len(rows) - 1)) / len(rows))))
    lf, sf = sans(int(min(36, ch * 0.26))), sans(int(min(22, ch * 0.15)), "Regular")
    pf2 = sans(int(min(70, ch * 0.45)), "Bold")
    for label, unit, val in rows:
        if rows_out is not None:
            rows_out.append((y, ch, label))
        if skip_rows:
            y += ch + gap
            continue
        box(img, [78, y, W - 78, y + ch], 22, fill=T["card"], outline=T["cardline"])
        d.rounded_rectangle([78, y + 16, 85, y + ch - 16], radius=3, fill=T["gold2"] + (255,))
        lm, sm = lf.getmetrics(), sf.getmetrics()
        th = lm[0] + lm[1] + sm[0] + sm[1] + 6
        ly = y + (ch - th) // 2
        draw_text(img, 116, ly, label, lf, T["label"], sp=1)
        draw_text(img, 116, ly + lm[0] + lm[1] + 4, unit, sf, T["muted"], sp=1)
        s = "-" if val is None else "\u20b9" + _inr(val)
        pm = pf2.getmetrics()
        draw_text(img, W - 112, y + (ch - pm[0] - pm[1]) // 2 + 2, s, pf2, None, anchor="r", grad=(T["gold1"], T["gold2"]))
        y += ch + gap
    y -= gap
    if note:
        draw_text(img, W // 2, y + int(14 * k), note, sans(int(24 * k + 3), "Regular"), T["muted"], anchor="m")

    fy = H - int(70 * k) - footer_h + int(30 * k)
    diamond_divider(img, fy, 360, T["gold2"] + (255,))
    fy += int(26 * k)
    nf = sans(int(34 * k + 2), "Medium")
    txt = "WhatsApp: 9009087382"
    isz = int(40 * k + 4)
    tw = int(text_w(txt, nf, 1))
    x0 = (W - (isz + 14 + tw)) // 2
    chat_icon(img, x0, fy + 2, isz, T["gold1"], T["gold2"])
    _, h = draw_text(img, x0 + isz + 14, fy, txt, nf, T["label"], sp=1)
    fy += h + int(4 * k)
    _, h = draw_text(img, W // 2, fy, "22 Jineshwar Market, Azad Chowk, Jaora (M.P.)", sans(int(27 * k + 1), "Regular"), T["muted"], anchor="m")
    fy += h + int(10 * k)
    draw_text(img, W // 2, fy, "@ss_jewellers_jaora", sans(int(31 * k + 2), "Medium"), None, anchor="m", grad=(T["gold1"], T["gold2"]))
    return img if transparent else img.convert("RGB")

def _inr(n):
    n = int(round(n))
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        g = []
        while len(head) > 2:
            g.insert(0, head[-2:])
            head = head[:-2]
        if head:
            g.insert(0, head)
        s = ",".join(g + [tail])
    return s


def render_cover(cfg, date_txt, line="COMMENT  “BHAV”"):
    """Reel cover (1080x1920): bina bhav ke bada banner. Zaroori cheezein beech ke 3:4 hisse mein (profile grid crop)."""
    W, H = 1080, 1920
    T = THEMES.get(cfg.get("theme"), THEMES["dark"])
    dark = cfg.get("theme", "dark") != "ivory"
    img = vgrad((W, H), T["bg1"], T["bg2"]).convert("RGB")
    glow = Image.new("RGB", (W // 4, H // 4), (0, 0, 0))
    ImageDraw.Draw(glow).ellipse([W // 4 * 0.05, H // 4 * 0.22, W // 4 * 0.95, H // 4 * 0.78], fill=T["glow"])
    glow = glow.filter(ImageFilter.GaussianBlur(40)).resize((W, H), Image.LANCZOS)
    img = ImageChops.add(img, glow.point(lambda v: int(v * (0.55 if dark else 0.14)))).convert("RGBA")
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([26, 26, W - 26, H - 26], radius=26, outline=T["gold2"] + (255,), width=3)
    box(img, [44, 44, W - 44, H - 44], 18, outline=T["gold1"] + (110,), width=1)
    g = (T["gold1"], T["gold2"])
    y = 270
    lg = gold_logo(300, T["gold1"], T["gold2"])
    img.alpha_composite(lg, ((W - lg.width) // 2, y)); y += lg.height + 26
    _, h = draw_text(img, W // 2, y, "SHREE SS", serif(104), None, sp=8, anchor="m", grad=g); y += h - 6
    _, h = draw_text(img, W // 2, y, "JEWELLERS", serif(104), None, sp=8, anchor="m", grad=g); y += h + 14
    diamond_divider(img, y, 560, T["gold2"] + (255,)); y += 54
    df = serif(88)
    while text_w(date_txt, df, 6) > W - 150 and df.size > 40:
        df = serif(df.size - 4)
    _, h = draw_text(img, W // 2, y, date_txt, df, T["title"], sp=6, anchor="m"); y += h + 6
    _, h = draw_text(img, W // 2, y, "LIVE BHAV", serif(150), None, sp=6, anchor="m", grad=g); y += h + 44
    cf = sans(48, "Bold")
    cw = int(text_w(line, cf, 3)) + 110; chh = 96
    box(img, [(W - cw) // 2, y, (W + cw) // 2, y + chh], chh // 2, fill=T["gold2"] + (255,))
    m = cf.getmetrics()
    draw_text(img, W // 2, y + (chh - m[0] - m[1]) // 2 + 2, line, cf, (20, 14, 6) if dark else (255, 250, 235), sp=3, anchor="m"); y += chh + 40
    draw_text(img, W // 2, y, "@ss_jewellers_jaora", sans(44, "Medium"), None, anchor="m", grad=g)
    return img.convert("RGB")
