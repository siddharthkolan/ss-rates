#!/usr/bin/env python3
# Shree SS Jewellers - Admin panel (backend). Sirf Python standard library, koi pip package nahi.
# Kaam: live rates + history, app config (GitHub par push), price calculator (/price), reply text.
import os, sys, json, time, sqlite3, threading, hashlib, hmac, secrets, base64, re, io, csv
import urllib.request, urllib.error, urllib.parse
from datetime import datetime, timezone, timedelta
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from http.cookies import SimpleCookie

VERSION = "1.1"
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("SSADMIN_DATA", "/opt/ssadmin/data")
PORT = int(os.environ.get("PORT", "8090"))
HOST = os.environ.get("BIND", "127.0.0.1")
FEED_URL = os.environ.get("FEED_URL", "https://bcast.ratnamgold.in:7768/VOTSBroadcastStreaming/Services/xml/GetLiveRateByTemplateID/ratnam")
os.makedirs(DATA, exist_ok=True)
os.makedirs(os.path.join(DATA, "versions"), exist_ok=True)

lock = threading.RLock()
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
    import rateimage
    IMG_OK, IMG_ERR = True, ""
except Exception as _e:
    rateimage, IMG_OK, IMG_ERR = None, False, str(_e)
try:
    import reel
except Exception:
    reel = None

# ---------------------------------------------------------------- json files
def jload(name, default):
    try:
        with open(os.path.join(DATA, name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

def jsave(name, obj, private=False):
    p = os.path.join(DATA, name)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")
    if private:
        os.chmod(tmp, 0o600)
    os.replace(tmp, p)

DEFAULT_SETTINGS = {
    "api_key": "",
    "github_token": "",
    "github_repo": "siddharthkolan/ss-rates",
    "github_branch": "main",
    "backup_feeds": [],
    "calc": {
        "gold24_id": "5873", "jewel_id": "5874", "silver_id": "5872",
        "gold24_div": 1.0, "jewel_div": 1.03, "silver_div": 1.0,
        "k22": 0.92, "k18": 0.75 / 0.995, "round": 100,
        "g24_add": 100, "silver_add": 200, "mk_step": 50,
    },
}

DEFAULT_TEMPLATE_PRICE = (
    "🛍️ {name}\n\n"
    "Weight: {weight} g ({purity})\n"
    "Sone ka rate: {rate_g} /gram\n"
    "Sone ki keemat: {metal}\n"
    "Making ({making_label}): {making}\n"
    "GST {gst_pct}%: {gst}\n\n"
    "✅ Total: {total}\n\n"
    "Rate live hai, dukaan par thoda badal sakta hai.\n"
    "Shree SS Jewellers, 22 Jineshwar Market, Azad Chowk, Jaora"
)

DEFAULT_PRICING = {"gst": 3, "round_total": 10, "bold_digits": True, "template": DEFAULT_TEMPLATE_PRICE, "products": []}

DEFAULT_REPLY = {"template": (
    "📅 Aaj ka bhav ({date})\n\n"
    "🥇 Sona 24K: {g24} /10 gram\n"
    "💍 Jewellery 22K: {j22} /10 gram\n"
    "💍 Jewellery 18K: {j18} /10 gram\n"
    "🥈 Chandi: {silver} /kg\n\n"
    "Rate mein badlav ho sakta hai. Pakka bhav dukaan par poochein.\n\n"
    "Shree SS Jewellers, 22 Jineshwar Market, Azad Chowk, Jaora\n\n"
    "GST and making charges not included")}

def get_settings():
    s = jload("settings.json", {})
    out = json.loads(json.dumps(DEFAULT_SETTINGS))
    for k, v in s.items():
        if k == "calc" and isinstance(v, dict):
            out["calc"].update(v)
        else:
            out[k] = v
    return out

def save_settings(s):
    jsave("settings.json", s, private=True)

_s = get_settings()
if not _s.get("api_key"):
    _s["api_key"] = secrets.token_hex(8)
    save_settings(_s)

# ---------------------------------------------------------------- auth
def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), 200000).hex()
    return {"salt": salt, "hash": h}

def check_pw(pw):
    a = jload("auth.json", None)
    if not a:
        return False
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(a["salt"]), 200000).hex()
    return hmac.compare_digest(h, a["hash"])

if not os.path.exists(os.path.join(DATA, "auth.json")):
    init = os.environ.get("ADMIN_PASSWORD", "")
    if not init:
        init = secrets.token_urlsafe(9)
        print("[ssadmin] ADMIN_PASSWORD diya nahi gaya, nayi password:", init, flush=True)
    jsave("auth.json", hash_pw(init), private=True)

sessions = {}          # token -> expiry
fails = {}             # ip -> [count, blocked_until]
SESSION_SECS = 12 * 3600

def new_session():
    t = secrets.token_urlsafe(32)
    with lock:
        now = time.time()
        for k in [k for k, v in sessions.items() if v < now]:
            sessions.pop(k, None)
        sessions[t] = now + SESSION_SECS
    return t

def valid_session(t):
    with lock:
        e = sessions.get(t or "")
        return bool(e and e > time.time())

# ---------------------------------------------------------------- feed
feed = {"rows": {}, "order": [], "ts": 0.0, "ok": False, "err": "starting", "src": ""}

def num(x):
    try:
        return float(str(x).replace(",", ""))
    except Exception:
        return None

def parse_feed(text):
    rows, order = {}, []
    for line in text.replace("\r", "").split("\n"):
        p = [x.strip() for x in line.split("\t")]
        p = [x for x in p if x != ""]
        if len(p) >= 4 and p[0].isdigit():
            rid = p[0]
            rows[rid] = {"id": rid, "name": p[1], "buy": num(p[2]), "sell": num(p[3]),
                         "high": num(p[4]) if len(p) > 4 else None, "low": num(p[5]) if len(p) > 5 else None}
            order.append(rid)
    return rows, order

def fetch_feed():
    req = urllib.request.Request(FEED_URL + "?_=" + str(int(time.time() * 1000)), headers={"User-Agent": "SSAdmin/1.0"})
    with urllib.request.urlopen(req, timeout=6) as r:
        return r.read().decode("utf-8", "replace")

def fetch_url(url):
    req = urllib.request.Request(url + ("&" if "?" in url else "?") + "_=" + str(int(time.time() * 1000)), headers={"User-Agent": "SSAdmin/1.0"})
    with urllib.request.urlopen(req, timeout=6) as r:
        return r.read().decode("utf-8", "replace")

def feed_sources():
    out = [("primary", FEED_URL)]
    for i, u in enumerate(get_settings().get("backup_feeds") or []):
        out.append(("backup %d" % (i + 1), u))
    return out

def feed_valid(rows):
    c = get_settings()["calc"]
    return all(sell_of(rows, c[k]) for k in ("gold24_id", "jewel_id", "silver_id"))

def feed_loop():
    last_save = 0
    while True:
        errs, got = [], False
        for name, url in feed_sources():
            try:
                raw = fetch_url(url)
                rows, order = parse_feed(raw)
                if not rows:
                    raise ValueError("koi row nahi")
                if not feed_valid(rows):
                    raise ValueError("zaroori rate id nahi mili")
                with lock:
                    prev = feed.get("src")
                    feed.update(rows=rows, order=order, ts=time.time(), ok=True, err="; ".join(errs), src=name, raw=raw)
                if prev != name:
                    print("[ssadmin] feed source:", name, flush=True)
                    jsave("feed_events.json", (jload("feed_events.json", []) + [{"t": int(time.time()), "src": name, "err": "; ".join(errs)}])[-30:])
                if time.time() - last_save > 60:
                    jsave("lastgood.json", {"ts": time.time(), "rows": rows, "order": order})
                    last_save = time.time()
                got = True
                break
            except Exception as e:
                errs.append("%s: %s" % (name, str(e)[:80]))
        if not got:
            with lock:
                feed["ok"] = False
                feed["err"] = "; ".join(errs)[:300]
        time.sleep(3)

CLONES = {"5874": ("9101", "g"), "6234": ("9102", "s"), "5873": ("9103", "g"), "5872": ("9104", "s")}

def shop_feed_text():
    """Ratnam ki raw feed + 4 naye rows (id 9101-9104): wahi 24K/chandi rows, markup ke saath.
    Purani rows jaisi hain waisi (jewellery ki ganana unhi se hoti hai)."""
    with lock:
        raw = feed.get("raw", "")
    c = get_settings()["calc"]
    out = raw.replace("\r", "").rstrip("\n").split("\n")
    extra = []
    for line in out:
        p = line.split("\t")
        for i, tok in enumerate(p):
            if tok.strip() in CLONES:
                nid, kind = CLONES[tok.strip()]
                add = c["g24_add"] if kind == "g" else c["silver_add"]
                q = list(p)
                q[i] = nid
                for j in range(i + 2, min(i + 6, len(q))):
                    t = q[j].strip().replace(",", "")
                    try:
                        q[j] = str(int(markup(float(t), add, c["mk_step"])))
                    except ValueError:
                        pass
                extra.append("\t".join(q))
                break
    return "\n".join(out + extra) + "\n"

def load_lastgood():
    d = jload("lastgood.json", None)
    if d and d.get("rows"):
        with lock:
            feed.update(rows=d["rows"], order=d["order"], ts=d["ts"], ok=False, err="restart ke baad purana data (live feed ka intezaar)")

def feed_fresh():
    with lock:
        return feed["ok"] and (time.time() - feed["ts"]) < 120

def sell_of(rows, rid):
    r = rows.get(str(rid))
    return r["sell"] if r and r["sell"] else None

def rhu(x, step):
    """Nazdeeki step par round, aadha ho to UPAR (155625 -> 155650, 155624 -> 155600)."""
    import math
    step = float(step) or 1
    return math.floor(float(x) / step + 0.5) * step

def markup(v, add, step):
    """Dikhane wala bhav: v + add, phir step (jaise 50) ke nazdeeki round figure par (aadha upar)."""
    return rhu(float(v) + float(add), step)

def derived(rows=None):
    """24K / 22K / 18K (10 gram) aur chandi (kg) - rate_server jaise hi formula."""
    with lock:
        rows = rows if rows is not None else feed["rows"]
    c = get_settings()["calc"]
    out = {}
    g = sell_of(rows, c["gold24_id"])
    gj = sell_of(rows, c["jewel_id"])
    sv = sell_of(rows, c["silver_id"])
    rnd = float(c.get("mk_step", 50)) or 50   # sab bhav 50 ke nazdeeki figure par
    if g:
        out["g24"] = markup(g / float(c["gold24_div"]), c["g24_add"], c["mk_step"])
    if gj:
        base = gj / float(c["jewel_div"])
        out["j22"] = rhu(base * float(c["k22"]), rnd)
        out["j18"] = rhu(base * float(c["k18"]), rnd)
    if sv:
        out["silver"] = markup(sv / float(c["silver_div"]), c["silver_add"], c["mk_step"])
    for key, rid in (("gold_usd", "5866"), ("silver_usd", "5867"), ("inr", "5868")):
        v = sell_of(rows, rid)
        if v:
            out[key] = v
    return out

# ---------------------------------------------------------------- formatting
def inr(n):
    n = int(round(n))
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups + [tail])
    return ("-" if n < 0 else "") + "₹" + s

BOLD = {ord(str(d)): chr(0x1D7EC + d) for d in range(10)}
def bold(s):
    return s.translate(BOLD)

IST = timezone(timedelta(hours=5, minutes=30))
def now_label():
    return datetime.now(IST).strftime("%d %b, %I:%M %p")

# ---------------------------------------------------------------- history
DB = os.path.join(DATA, "history.db")
def db():
    c = sqlite3.connect(DB, timeout=10)
    c.execute("CREATE TABLE IF NOT EXISTS h (ts INTEGER, k TEXT, v REAL)")
    c.execute("CREATE INDEX IF NOT EXISTS hk ON h (k, ts)")
    return c

# ---------------------------------------------------------------- leads
LEAD_STATUS = ("new", "contacted", "visited", "bought", "closed")
def ldb():
    c = sqlite3.connect(DB, timeout=10)
    c.execute("""CREATE TABLE IF NOT EXISTS leads (id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, name TEXT, contact TEXT,
                 channel TEXT, interest TEXT, source TEXT, status TEXT DEFAULT 'new', note TEXT DEFAULT '', seen INTEGER DEFAULT 1)""")
    return c

def add_lead(name, contact, channel, interest, source):
    clip = lambda x, n: str(x or "").strip()[:n]
    name, contact, channel, interest, source = clip(name, 60), clip(contact, 40), clip(channel, 20), clip(interest, 120), clip(source, 60)
    if not (name or contact):
        raise ValueError("name ya contact chahiye")
    c = ldb()
    # ek hi contact + interest 12 ghante mein dobara na jude (ManyChat retry / double click)
    if contact:
        r = c.execute("SELECT id FROM leads WHERE contact=? AND interest=? AND ts>?", (contact, interest, int(time.time()) - 43200)).fetchone()
        if r:
            c.close()
            return r[0], False
    cur = c.execute("INSERT INTO leads (ts,name,contact,channel,interest,source) VALUES (?,?,?,?,?,?)",
                    (int(time.time()), name, contact, channel, interest, source))
    c.commit()
    lid = cur.lastrowid
    c.close()
    return lid, True

def list_leads(status=None, limit=300):
    c = ldb()
    sql, args = "SELECT id,ts,name,contact,channel,interest,source,status,note FROM leads", []
    if status in LEAD_STATUS:
        sql += " WHERE status=?"; args.append(status)
    rows = c.execute(sql + " ORDER BY ts DESC LIMIT ?", args + [limit]).fetchall()
    counts = dict(c.execute("SELECT status,COUNT(*) FROM leads GROUP BY status").fetchall())
    today = c.execute("SELECT COUNT(*) FROM leads WHERE ts>=?", (int(datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()),)).fetchone()[0]
    c.close()
    keys = ("id", "ts", "name", "contact", "channel", "interest", "source", "status", "note")
    return [dict(zip(keys, r)) for r in rows], counts, today

def record_loop():
    last_prune = 0
    while True:
        time.sleep(60)
        try:
            if not feed_fresh():
                continue
            d = derived()
            ts = int(time.time())
            c = db()
            c.executemany("INSERT INTO h VALUES (?,?,?)", [(ts, k, v) for k, v in d.items()])
            if ts - last_prune > 86400:
                c.execute("DELETE FROM h WHERE ts < ?", (ts - 400 * 86400,))
                last_prune = ts
            c.commit()
            c.close()
        except Exception as e:
            print("[ssadmin] history error:", e, flush=True)

RANGES = {"1d": 86400, "7d": 7 * 86400, "30d": 30 * 86400, "90d": 90 * 86400, "365d": 365 * 86400}
SERIES = ["j22", "j18", "g24", "silver", "gold_usd", "silver_usd", "inr"]

def history(key, rng):
    secs = RANGES.get(rng, 86400)
    c = db()
    rows = c.execute("SELECT ts, v FROM h WHERE k=? AND ts>=? ORDER BY ts", (key, int(time.time()) - secs)).fetchall()
    c.close()
    return rows

# ---------------------------------------------------------------- config
CONFIG_FILE = "config.json"
GH_API = "https://api.github.com"

def gh_request(method, path, token=None, body=None):
    s = get_settings()
    url = GH_API + path.replace("{repo}", s["github_repo"])
    headers = {"User-Agent": "SSAdmin/1.0", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode()).get("message", "")
        except Exception:
            msg = ""
        raise RuntimeError("GitHub %s: %s" % (e.code, msg or e.reason))

def gh_get_config():
    s = get_settings()
    j = gh_request("GET", "/repos/{repo}/contents/config.json?ref=" + urllib.parse.quote(s["github_branch"]), s["github_token"] or None)
    return json.loads(base64.b64decode(j["content"]).decode("utf-8")), j["sha"]

def gh_push_config(cfg, message):
    s = get_settings()
    if not s["github_token"]:
        raise RuntimeError("GitHub token set nahi hai (Account tab mein daalo)")
    _, sha = gh_get_config()
    text = json.dumps(cfg, ensure_ascii=False, indent=2) + "\n"
    j = gh_request("PUT", "/repos/{repo}/contents/config.json", s["github_token"], {
        "message": message or "Admin panel se config update",
        "content": base64.b64encode(text.encode("utf-8")).decode(),
        "sha": sha, "branch": s["github_branch"]})
    return j.get("commit", {}).get("sha", "")[:7]

def load_config():
    cfg = jload(CONFIG_FILE, None)
    if cfg is None:
        cfg, _ = gh_get_config()
        jsave(CONFIG_FILE, cfg)
    return cfg

URL_RE = re.compile(r"^(https://\S{4,390}|tel:\+?\d{6,15})$")
ID_RE = re.compile(r"^\d{1,6}$")
COL_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

def check_ids(errs, v, where):
    if not isinstance(v, list) or len(v) > 12:
        errs.append(where + ": list honi chahiye (max 12)")
        return
    for i in v:
        if not (isinstance(i, str) and ID_RE.match(i)):
            errs.append("%s: '%s' galat ID (sirf 1-6 digit)" % (where, i))

def check_jewellery(errs, cards, where):
    if not isinstance(cards, list) or len(cards) > 4:
        errs.append(where + ": max 4 cards")
        return
    for ci, cd in enumerate(cards):
        w = "%s card %d" % (where, ci + 1)
        if not isinstance(cd, dict):
            errs.append(w + ": galat format"); continue
        if not (isinstance(cd.get("title"), str) and 0 < len(cd["title"]) <= 20):
            errs.append(w + ": title 1-20 akshar")
        g = cd.get("gst")
        if not (isinstance(g, (int, float)) and 0 <= g <= 28):
            errs.append(w + ": GST 0-28 hona chahiye")
        items = cd.get("items")
        if not isinstance(items, list) or not (1 <= len(items) <= 4):
            errs.append(w + ": 1 se 4 items chahiye"); continue
        for ii, it in enumerate(items):
            x = "%s item %d" % (w, ii + 1)
            if not (isinstance(it.get("src"), str) and ID_RE.match(it["src"])):
                errs.append(x + ": src ID galat")
            if not (isinstance(it.get("label"), str) and 0 < len(it["label"]) <= 14):
                errs.append(x + ": label 1-14 akshar")
            f = it.get("factor")
            if not (isinstance(f, (int, float)) and 0.05 <= f <= 2):
                errs.append(x + ": factor 0.05 se 2")
            if it.get("unit") not in ("10g", "kg"):
                errs.append(x + ": unit 10g ya kg")
            r = it.get("round")
            if r is not None and not (isinstance(r, (int, float)) and 1 <= r <= 1000):
                errs.append(x + ": round 1 se 1000")

def validate_config(cfg):
    errs = []
    if not isinstance(cfg, dict):
        return ["config object honi chahiye"]
    if len(json.dumps(cfg)) > 120000:
        errs.append("config bahut badi hai")
    if "feedUrl" in cfg and not (isinstance(cfg["feedUrl"], str) and re.match(r"^https://[^\s\"'<>]{4,290}$", cfg["feedUrl"])):
        errs.append("feedUrl https se shuru hona chahiye")
    for k, n in (("shopName", 60), ("subtitle", 100)):
        if k in cfg and not (isinstance(cfg[k], str) and len(cfg[k]) <= n):
            errs.append("%s: max %d akshar" % (k, n))
    b = cfg.get("banner")
    if b is not None:
        if not isinstance(b, dict): errs.append("banner galat")
        else:
            if "text" in b and not (isinstance(b["text"], str) and len(b["text"]) <= 200): errs.append("banner text max 200")
            if "color" in b and not (isinstance(b["color"], str) and COL_RE.match(b["color"])): errs.append("banner color #rrggbb")
    for k in ("ticker", "notification"):
        v = cfg.get(k)
        if v is not None and not isinstance(v, dict):
            errs.append(k + " galat")
    ln = cfg.get("links")
    if ln is not None:
        if not isinstance(ln, dict): errs.append("links galat")
        else:
            for k, v in ln.items():
                if not isinstance(v, dict): errs.append("link " + k + " galat"); continue
                if "url" in v and not (isinstance(v["url"], str) and URL_RE.match(v["url"])):
                    errs.append("link %s: url https:// ya tel:+91... se shuru ho" % k)
                if "label" in v and not (isinstance(v["label"], str) and len(v["label"]) <= 14):
                    errs.append("link %s: label max 14" % k)
    for sect, prefix in ((cfg, ""), (cfg.get("tv") or {}, "tv."), (cfg.get("phone") or {}, "phone.")):
        if not isinstance(sect, dict):
            errs.append(prefix + "section galat"); continue
        for k in ("leftIds", "hideIds"):
            if k in sect: check_ids(errs, sect[k], prefix + k)
        if "jewellery" in sect: check_jewellery(errs, sect["jewellery"], prefix + "jewellery")
    th = cfg.get("theme")
    if th is not None and not (isinstance(th, dict) and (("fontScale" not in th) or (isinstance(th["fontScale"], (int, float)) and 0.6 <= th["fontScale"] <= 1.6))):
        errs.append("theme.fontScale 0.6 se 1.6")
    return errs

def save_config(cfg, push, message):
    errs = validate_config(cfg)
    if errs:
        raise ValueError("; ".join(errs[:8]))
    with lock:
        jsave(CONFIG_FILE, cfg)
        jsave("versions/config-%s.json" % datetime.now(IST).strftime("%Y%m%d-%H%M%S"), cfg)
        names = sorted(os.listdir(os.path.join(DATA, "versions")))
        for n in names[:-60]:
            try: os.remove(os.path.join(DATA, "versions", n))
            except OSError: pass
    commit = ""
    if push:
        commit = gh_push_config(cfg, message)
        meta = {"time": int(time.time()), "commit": commit}
        jsave("push_meta.json", meta)
    return commit

# ---------------------------------------------------------------- pricing
def get_pricing():
    p = jload("pricing.json", {})
    out = json.loads(json.dumps(DEFAULT_PRICING))
    out.update({k: v for k, v in p.items() if k in out})
    return out

PURITY_KEY = {"24K": "g24", "22K": "j22", "18K": "j18", "SILVER": "silver"}

def calc_price(weight, purity, mtype, mval, gst_pct, rnd):
    d = derived()
    key = PURITY_KEY.get(str(purity).upper())
    if not key or key not in d:
        raise ValueError("is purity ka rate abhi available nahi")
    weight = float(weight); mval = float(mval or 0); gst_pct = float(gst_pct)
    rate_g = d[key] / (1000.0 if key == "silver" else 10.0)
    metal = weight * rate_g
    if mtype == "percent":
        making = metal * mval / 100.0; label = ("%g%%" % mval)
    elif mtype == "per_gram":
        making = weight * mval; label = ("₹%g/gram" % mval)
    else:
        making = mval; label = "flat"
    sub = metal + making
    gst = sub * gst_pct / 100.0
    total = sub + gst
    rnd = float(rnd) if rnd else 1
    total_r = round(total / rnd) * rnd
    return {"purity": str(purity).upper(), "weight": weight, "rate_g": rate_g, "metal": metal, "making": making,
            "making_label": label, "subtotal": sub, "gst_pct": gst_pct, "gst": gst, "total": total, "total_rounded": total_r}

def render_price(name, r, pricing):
    vals = {"name": name or "Item", "weight": ("%g" % r["weight"]), "purity": r["purity"],
            "rate_g": inr(r["rate_g"]), "metal": inr(r["metal"]), "making": inr(r["making"]),
            "making_label": r["making_label"], "gst_pct": ("%g" % r["gst_pct"]), "gst": inr(r["gst"]),
            "total": inr(r["total_rounded"]), "date": now_label()}
    t = pricing.get("template") or DEFAULT_TEMPLATE_PRICE
    for k, v in vals.items():
        t = t.replace("{" + k + "}", bold(v) if pricing.get("bold_digits") and k not in ("name", "purity", "making_label") else v)
    return t

def manychat(text, ch):
    ch = ch if ch in ("whatsapp", "instagram", "messenger") else "whatsapp"
    return {"version": "v2", "content": {"type": ch, "messages": [{"type": "text", "text": text}], "actions": [], "quick_replies": []}}

# ---------------------------------------------------------------- reply template
def get_reply():
    r = jload("reply.json", {})
    t = r.get("template")
    return {"template": t if isinstance(t, str) and t.strip() else DEFAULT_REPLY["template"]}

def render_reply(template):
    d = derived()
    if not all(k in d for k in ("g24", "j22", "j18", "silver")):
        raise ValueError("rates abhi available nahi")
    vals = {"date": now_label(), "g24": inr(d["g24"]), "j22": inr(d["j22"]), "j18": inr(d["j18"]), "silver": inr(d["silver"])}
    for k, v in vals.items():
        template = template.replace("{" + k + "}", v if k == "date" else bold(v))
    return template

# ---------------------------------------------------------------- daily rate image
DEFAULT_IMG = {"enabled": True, "time": "10:00", "theme": "dark", "heading": "AAJ KA BHAV",
               "note": "* GST aur making charges alag. Bhav pal-pal badalte hain.", "show_18k": True, "show_silver": True,
               "festivals": [], "reel": True, "voice": True, "off_days": []}
DAILY_DIR = os.path.join(DATA, "daily")
os.makedirs(DAILY_DIR, exist_ok=True)

def get_imgcfg():
    c = dict(DEFAULT_IMG)
    c.update({k: v for k, v in jload("imgcfg.json", {}).items() if k in DEFAULT_IMG})
    return c

def is_off_day(dt=None):
    """Panel mein 'band din' (jaise Ravivaar) - us din image/reel na banti hai na post hoti hai."""
    dt = dt or datetime.now(IST)
    return dt.weekday() in (get_imgcfg().get("off_days") or [])

def festival_for(day, cfg):
    """day = 'YYYY-MM-DD'. date 'YYYY-MM-DD' (ek baar) ya 'MM-DD' (har saal)."""
    for f in cfg.get("festivals") or []:
        d = f.get("date", "")
        if d == day or d == day[5:]:
            return f
    return None

def effective_cfg(cfg, day=None):
    day = day or datetime.now(IST).strftime("%Y-%m-%d")
    f = festival_for(day, cfg)
    if not f:
        return cfg
    c = dict(cfg)
    for k in ("heading", "note", "theme"):
        if f.get(k):
            c[k] = f[k]
    return c

def clean_imgcfg(b, base=None):
    c = dict(base or get_imgcfg())
    if "enabled" in b: c["enabled"] = bool(b["enabled"])
    if "show_18k" in b: c["show_18k"] = bool(b["show_18k"])
    if "show_silver" in b: c["show_silver"] = bool(b["show_silver"])
    if "reel" in b: c["reel"] = bool(b["reel"])
    if "voice" in b: c["voice"] = bool(b["voice"])
    if "off_days" in b:
        c["off_days"] = sorted({int(x) for x in (b["off_days"] or []) if str(x) in "0123456"})
    if "time" in b:
        if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(b["time"])): raise ValueError("time HH:MM (24 ghante) mein likho")
        c["time"] = str(b["time"])
    if "theme" in b:
        if b["theme"] not in ("dark", "ivory"): raise ValueError("theme dark ya ivory")
        c["theme"] = b["theme"]
    if "heading" in b:
        if not (0 < len(str(b["heading"])) <= 24): raise ValueError("heading 1-24 akshar")
        c["heading"] = str(b["heading"])
    if "note" in b:
        if len(str(b["note"])) > 80: raise ValueError("note max 80 akshar")
        c["note"] = str(b["note"])
    if "festivals" in b:
        fs = []
        for f in (b["festivals"] or [])[:40]:
            d = str(f.get("date", "")).strip()
            if not re.match(r"^(\d{4}-)?(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$", d):
                raise ValueError("tareekh YYYY-MM-DD ya MM-DD ho: " + d)
            h = str(f.get("heading", "")).strip()
            if not (0 < len(h) <= 24): raise ValueError("festival heading 1-24 akshar")
            n = str(f.get("note", ""))
            if len(n) > 80: raise ValueError("festival note max 80 akshar")
            th = f.get("theme") or ""
            if th not in ("", "dark", "ivory"): raise ValueError("theme dark ya ivory")
            fs.append({"date": d, "name": str(f.get("name", h))[:40], "heading": h, "note": n, "theme": th})
        c["festivals"] = fs
    return c

def make_image(fmt, cfg=None):
    if not IMG_OK:
        raise RuntimeError("Pillow install nahi hai: " + IMG_ERR)
    if fmt not in rateimage.SIZES:
        raise ValueError("fmt post/story/square")
    d = derived()
    if not all(k in d for k in ("g24", "j22", "j18", "silver")):
        raise ValueError("rates abhi available nahi")
    when = datetime.now(IST).strftime("%d %B %Y  \u00b7  %I:%M %p").lstrip("0")
    im = rateimage.render(fmt, d, cfg or effective_cfg(get_imgcfg()), when)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()

def app_icon(size):
    from PIL import Image
    bg = Image.new("RGB", (size, size), (20, 17, 10))
    lg = rateimage.gold_logo(int(size * 0.62), rateimage.THEMES["dark"]["gold1"], rateimage.THEMES["dark"]["gold2"]).convert("RGBA")
    bg = bg.convert("RGBA")
    bg.alpha_composite(lg, ((size - lg.width) // 2, (size - lg.height) // 2))
    buf = io.BytesIO(); bg.convert("RGB").save(buf, "PNG")
    return buf.getvalue()

def daily_files():
    try:
        return sorted([n for n in os.listdir(DAILY_DIR) if re.match(r"^\d{4}-\d{2}-\d{2}-((post|story|square)\.png|reel\.mp4)$", n)], reverse=True)
    except OSError:
        return []

def run_daily(day=None):
    day = day or datetime.now(IST).strftime("%Y-%m-%d")
    cfg = effective_cfg(get_imgcfg(), day)
    for fmt in ("post", "story", "square"):
        data = make_image(fmt, cfg)
        with open(os.path.join(DAILY_DIR, "%s-%s.png" % (day, fmt)), "wb") as f:
            f.write(data)
    names = daily_files()
    for n in names[120:]:
        try: os.remove(os.path.join(DAILY_DIR, n))
        except OSError: pass
    jsave("daily_state.json", {"date": day, "time": int(time.time())})
    return day

DEFAULT_REELCFG = {"engine": "google", "gender": "female", "eleven_voice_female": "", "eleven_voice_male": "",
                   "eleven_voice_female_name": "", "eleven_voice_male_name": "", "note": "", "script": {},
                   "smallest_voice_female": "", "smallest_voice_male": "", "smallest_voice_female_name": "", "smallest_voice_male_name": "",
                   "bg_on": True, "bg_own": True, "bg_stock": True}

def get_reelcfg():
    c = json.loads(json.dumps(DEFAULT_REELCFG))
    for k, v in jload("reelcfg.json", {}).items():
        if k in c:
            c[k] = v
    return c

def clean_reelcfg(b, base=None):
    c = base or get_reelcfg()
    if "engine" in b:
        if b["engine"] not in ("google", "eleven", "smallest"): raise ValueError("engine google, eleven ya smallest")
        c["engine"] = b["engine"]
    if "gender" in b:
        if b["gender"] not in ("female", "male"): raise ValueError("gender female ya male")
        c["gender"] = b["gender"]
    for k in ("eleven_voice_female", "eleven_voice_male"):
        if k in b:
            v = str(b[k]).strip()
            if v and not re.match(r"^[A-Za-z0-9]{10,40}$", v): raise ValueError("voice id galat")
            c[k] = v
    for k in ("smallest_voice_female", "smallest_voice_male"):
        if k in b:
            v = str(b[k]).strip()
            if v and not re.match(r"^[A-Za-z0-9_\-]{2,80}$", v): raise ValueError("smallest voice id galat")
            c[k] = v
    for k in ("eleven_voice_female_name", "eleven_voice_male_name", "smallest_voice_female_name", "smallest_voice_male_name"):
        if k in b: c[k] = str(b[k])[:60]
    for k in ("bg_on", "bg_own", "bg_stock"):
        if k in b: c[k] = bool(b[k])
    if "note" in b:
        if len(str(b["note"])) > 80: raise ValueError("on-screen line max 80 akshar")
        c["note"] = str(b["note"])
    if "script" in b:
        sc = {}
        src = b["script"] or {}
        for k in ("intro", "live", "g24", "j22", "j18", "silver", "outro"):
            if k not in src: continue
            v = str(src.get(k, "")).strip()
            if len(v) > 220: raise ValueError(k + " bahut lamba (max 220 akshar)")
            if v or k == "live": sc[k] = v
        c["script"] = sc
    return c

def eleven_req(path, key, data=None, accept="application/json"):
    req = urllib.request.Request("https://api.elevenlabs.io" + path, data=data, method="POST" if data is not None else "GET",
                                 headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read().decode("utf-8", "replace")); det = d.get("detail"); det = det.get("message") if isinstance(det, dict) else det
        except Exception:
            det = ""
        raise RuntimeError("ElevenLabs %s: %s" % (e.code, str(det)[:160]))


# ---------------------------------------------------------------- reel background video
BG_OWN = os.path.join(DATA, "bg", "own")
BG_STOCK = os.path.join(DATA, "bg", "stock")
BG_MAX_BYTES = 250 * 1024 * 1024
PEXELS_QUERIES = ["gold jewellery model", "woman wearing gold necklace", "bridal jewellery", "gold jewelry close up", "jewelry shop showcase", "gold bangles", "diamond ring close up", "indian bride jewellery"]

def _bgdirs():
    for d in (BG_OWN, BG_STOCK):
        os.makedirs(d, exist_ok=True)

def bg_norm(src, dst):
    import subprocess
    """Koi bhi video -> 720x1280, 24fps, bina awaaz, max 20 sec (chhota file, reel mein tez)."""
    ff = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bin", "ffmpeg")
    if not os.path.exists(ff):
        ff = "/opt/ssadmin/bin/ffmpeg" if os.path.exists("/opt/ssadmin/bin/ffmpeg") else "ffmpeg"
    tmp = dst + ".part.mp4"
    subprocess.run([ff, "-y", "-v", "error", "-i", src, "-t", "20", "-an", "-vf", "scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,fps=24,setsar=1",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "27", "-pix_fmt", "yuv420p", "-movflags", "+faststart", tmp], check=True, timeout=240)
    os.replace(tmp, dst)

def bg_files(d):
    _bgdirs()
    return sorted(n for n in os.listdir(d) if n.endswith(".mp4") and not n.endswith(".part.mp4"))

def pexels_fetch(key, n=3):
    """Free stock clips (Pexels licence: free, attribution zaruri nahi) - portrait, jewellery/insaan. Cache max 30."""
    import random
    _bgdirs()
    got = 0
    q = random.sample(PEXELS_QUERIES, 2)
    for term in q:
        url = "https://api.pexels.com/videos/search?" + urllib.parse.urlencode({"query": term, "orientation": "portrait", "size": "medium", "per_page": 15, "page": random.randint(1, 2)})
        rq = urllib.request.Request(url, headers={"Authorization": key, "User-Agent": "SSAdmin/1.0"})
        with urllib.request.urlopen(rq, timeout=30) as r:
            vids = json.loads(r.read().decode("utf-8")).get("videos", [])
        random.shuffle(vids)
        for v in vids:
            if got >= n: break
            name = "pexels_%s.mp4" % v.get("id")
            if not re.match(r"^pexels_\d+\.mp4$", name) or os.path.exists(os.path.join(BG_STOCK, name)): continue
            if (v.get("duration") or 0) < 5: continue
            fl = [f for f in v.get("video_files", []) if f.get("link", "").startswith("https://") and (f.get("height") or 0) >= (f.get("width") or 0) and 540 <= (f.get("width") or 0) <= 1100]
            if not fl: continue
            fl.sort(key=lambda f: abs((f.get("width") or 0) - 720))
            raw = os.path.join(BG_STOCK, name + ".dl")
            try:
                rq2 = urllib.request.Request(fl[0]["link"], headers={"User-Agent": "SSAdmin/1.0"})
                with urllib.request.urlopen(rq2, timeout=90) as r, open(raw, "wb") as f:
                    tot = 0
                    while True:
                        b = r.read(1 << 20)
                        if not b: break
                        tot += len(b)
                        if tot > 60 * 1024 * 1024: raise RuntimeError("clip bahut badi")
                        f.write(b)
                bg_norm(raw, os.path.join(BG_STOCK, name)); got += 1
            except Exception:
                pass
            finally:
                try: os.remove(raw)
                except OSError: pass
    fs = bg_files(BG_STOCK)
    for n_ in fs[:-30]:
        try: os.remove(os.path.join(BG_STOCK, n_))
        except OSError: pass
    return got

def bg_pick(rc, day):
    """Aaj ke liye background clip: apni + stock mein se, kal wali dobara nahi."""
    import random
    _bgdirs()
    if rc.get("bg_stock", True) and get_settings().get("pexels_key") and len(bg_files(BG_STOCK)) < 6:
        try: pexels_fetch(get_settings()["pexels_key"], 3)
        except Exception as e: reel_state["bgerr"] = str(e)[:120]
    pool = []
    if rc.get("bg_own", True): pool += [os.path.join(BG_OWN, n) for n in bg_files(BG_OWN)]
    if rc.get("bg_stock", True): pool += [os.path.join(BG_STOCK, n) for n in bg_files(BG_STOCK)]
    if not pool: return None
    last = jload("bg_state.json", {}).get("last", "")
    cand = [p for p in pool if os.path.basename(p) != last] or pool
    pick = random.choice(cand)
    jsave("bg_state.json", {"last": os.path.basename(pick), "day": day})
    return pick

reel_state = {"running": False, "progress": 0.0, "err": "", "info": None, "day": ""}

def reel_ready():
    return bool(reel) and IMG_OK and reel.have_ffmpeg()

def run_reel(day=None):
    """Alag thread mein chalta hai (kai minute lag sakte hain)."""
    day = day or datetime.now(IST).strftime("%Y-%m-%d")
    with lock:
        if reel_state["running"]:
            return False
        reel_state.update(running=True, progress=0.0, err="", day=day)
    def job():
        try:
            if not reel_ready():
                raise RuntimeError("ffmpeg ya reel.py install nahi hai")
            cfg = effective_cfg(get_imgcfg(), day)
            d = derived()
            if not all(k in d for k in ("g24", "j22", "j18", "silver")):
                raise ValueError("rates abhi available nahi")
            when = datetime.now(IST).strftime("%d %B %Y  \u00b7  %I:%M %p").lstrip("0")
            out = os.path.join(DAILY_DIR, "%s-reel.mp4" % day)
            tmpo = out + ".part.mp4"
            rc = get_reelcfg()
            rc["eleven_key"] = get_settings().get("eleven_key", "")
            rc["smallest_key"] = get_settings().get("smallest_key", "")
            if rc.get("bg_on", True):
                try: rc["_bg_clip"] = bg_pick(rc, day)
                except Exception as e: reel_state["bgerr"] = str(e)[:120]
            if rc.get("note"):
                cfg = dict(cfg); cfg["note"] = rc["note"]
            info = reel.make_reel(d, cfg, when, datetime.strptime(day, "%Y-%m-%d").date(), tmpo, voice=cfg.get("voice", True),
                                  progress=lambda p: reel_state.update(progress=round(p, 2)), rc=rc)
            os.replace(tmpo, out)
            reel_state["info"] = info
            jsave("reel_state.json", {"date": day, "time": int(time.time()), **info})
        except Exception as e:
            reel_state["err"] = str(e)[:300]
        finally:
            reel_state["running"] = False
    threading.Thread(target=job, daemon=True).start()
    return True

# ---------------------------------------------------------------- instagram auto post
IG_API = "https://graph.facebook.com/v21.0"
DEFAULT_IGPOST = {"enabled": False, "time": "09:30", "fmt": "post", "reel": False, "reel_time": "10:30",
    "caption": "\U0001F64F Shree S S Jewellers, Jaora\nAaj ka live bhav ({date})\n\n24K sona: {g24}\n22K jewellery: {j22}\n18K jewellery: {j18}\nChandi: {silver}/kg\n\nBhav GST aur making ke bina. Live bhav ke liye 'bhav' comment ya DM karein.\n\U0001F4CD Jineshwar Market, Azad Chowk, Jaora\n#goldrate #silverrate #jaora #shreesjewellers #todaygoldrate"}

def get_igpost():
    c = dict(DEFAULT_IGPOST)
    c.update({k: v for k, v in jload("igpost.json", {}).items() if k in DEFAULT_IGPOST or k in ("last_date", "last_result", "tries", "reel_last_date", "reel_tries", "reel_last_try")})
    return c

def ig_caption(tpl):
    d = derived()
    vals = {"date": datetime.now(IST).strftime("%d %b %Y, %I:%M %p"), "g24": inr(d.get("g24", 0)), "j22": inr(d.get("j22", 0)),
            "j18": inr(d.get("j18", 0)), "silver": inr(d.get("silver", 0))}
    for k, v in vals.items():
        tpl = tpl.replace("{" + k + "}", v)
    return tpl[:2000]

def ig_call(path, data=None, token=""):
    url = IG_API + path
    body = urllib.parse.urlencode(dict(data or {}, access_token=token)).encode() if data is not None else None
    if data is None:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode({"access_token": token})
    req = urllib.request.Request(url, data=body, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            m = json.loads(e.read().decode()).get("error", {}).get("message", "")
        except Exception:
            m = ""
        raise RuntimeError("Instagram: " + (m or "HTTP %d" % e.code))

def ig_publish_now(host=None):
    s = get_settings()
    tok, uid = s.get("ig_token", ""), s.get("ig_user_id", "")
    if not tok or not uid:
        raise ValueError("Instagram token aur user id pehle save karo")
    if not feed_fresh():
        raise ValueError("rates abhi available nahi")
    c = get_igpost()
    fmt = c["fmt"] if c["fmt"] in ("post", "story", "square") else "post"
    host = host or s.get("public_host") or "201-18-204-13.sslip.io"
    img = "https://%s/rate-image.jpg?key=%s&fmt=%s&t=%d" % (host, s["api_key"], fmt, int(time.time()))
    data = {"image_url": img}
    if fmt == "story":
        data["media_type"] = "STORIES"
    else:
        data["caption"] = ig_caption(c["caption"])
    cid = ig_call("/%s/media" % uid, data, tok)["id"]
    for _ in range(20):
        st = ig_call("/%s?fields=status_code" % cid, None, tok).get("status_code")
        if st == "FINISHED":
            break
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError("Instagram image process nahi kar paya (%s)" % st)
        time.sleep(3)
    return ig_call("/%s/media_publish" % uid, {"creation_id": cid}, tok).get("id")

def ig_reel_now(host=None, day=None):
    s = get_settings()
    tok, uid = s.get("ig_token", ""), s.get("ig_user_id", "")
    if not tok or not uid:
        raise ValueError("Instagram token aur user id pehle save karo")
    day = day or datetime.now(IST).strftime("%Y-%m-%d")
    if not os.path.exists(os.path.join(DAILY_DIR, day + "-reel.mp4")):
        raise ValueError("aaj ki reel abhi bani nahi")
    host = host or s.get("public_host") or "201-18-204-13.sslip.io"
    vid = "https://%s/rate-reel.mp4?key=%s&d=%s" % (host, s["api_key"], day)
    c = get_igpost()
    cover = "https://%s/rate-image.jpg?key=%s&fmt=cover&t=%d" % (host, s["api_key"], int(time.time()))
    cid = ig_call("/%s/media" % uid, {"media_type": "REELS", "video_url": vid, "cover_url": cover, "share_to_feed": "true", "caption": ig_caption(c["caption"])}, tok)["id"]
    for _ in range(60):
        st = ig_call("/%s?fields=status_code" % cid, None, tok).get("status_code")
        if st == "FINISHED":
            break
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError("Instagram reel process nahi kar paya (%s)" % st)
        time.sleep(5)
    else:
        raise RuntimeError("reel process hone mein bahut der lagi")
    return ig_call("/%s/media_publish" % uid, {"creation_id": cid}, tok).get("id")

def ig_save(c):
    jsave("igpost.json", {k: v for k, v in c.items() if k in DEFAULT_IGPOST or k in ("last_date", "last_result", "tries", "last_try", "reel_last_date", "reel_tries", "reel_last_try")})

def ig_loop():
    while True:
        time.sleep(30)
        try:
            c = get_igpost()
            if c.get("reel") and not is_off_day():
                n0 = datetime.now(IST); t0 = n0.strftime("%Y-%m-%d")
                if c.get("reel_last_date") != t0 and n0.strftime("%H:%M") >= c["reel_time"] and os.path.exists(os.path.join(DAILY_DIR, t0 + "-reel.mp4")) \
                        and not (int(c.get("reel_tries", 0)) >= 3 and c.get("reel_last_try") == t0):
                    try:
                        rid = ig_reel_now()
                        c.update({"reel_last_date": t0, "reel_tries": 0, "last_result": "reel ok " + n0.strftime("%H:%M") + " id " + str(rid)})
                        print("[ssadmin] instagram reel post ho gayi:", rid, flush=True)
                    except Exception as e:
                        c["reel_tries"] = (int(c.get("reel_tries", 0)) + 1) if c.get("reel_last_try") == t0 else 1
                        c["reel_last_try"] = t0
                        c["last_result"] = "reel error " + n0.strftime("%H:%M") + ": " + str(e)[:200]
                        print("[ssadmin] instagram reel error:", e, flush=True)
                    ig_save(c)
            c = get_igpost()
            if not (c["enabled"] and IMG_OK and feed_fresh()) or is_off_day():
                continue
            now = datetime.now(IST)
            today = now.strftime("%Y-%m-%d")
            if c.get("last_date") == today or now.strftime("%H:%M") < c["time"] or int(c.get("tries", 0)) >= 3 and c.get("last_try") == today:
                continue
            try:
                pid = ig_publish_now()
                c.update({"last_date": today, "last_result": "ok " + now.strftime("%H:%M") + " id " + str(pid), "tries": 0})
                print("[ssadmin] instagram post ho gayi:", pid, flush=True)
            except Exception as e:
                c["tries"] = (int(c.get("tries", 0)) + 1) if c.get("last_try") == today else 1
                c["last_try"] = today
                c["last_result"] = "error " + now.strftime("%H:%M") + ": " + str(e)[:200]
                print("[ssadmin] instagram post error:", e, flush=True)
                time.sleep(120)
            keep = {k: v for k, v in c.items() if k in DEFAULT_IGPOST or k in ("last_date", "last_result", "tries", "last_try", "reel_last_date", "reel_tries", "reel_last_try")}
            jsave("igpost.json", keep)
        except Exception as e:
            print("[ssadmin] ig_loop error:", e, flush=True)

def daily_loop():
    while True:
        time.sleep(30)
        try:
            cfg = get_imgcfg()
            if not (cfg["enabled"] and IMG_OK and feed_fresh()):
                continue
            now = datetime.now(IST)
            today = now.strftime("%Y-%m-%d")
            if is_off_day(now):
                continue
            if jload("daily_state.json", {}).get("date") == today:
                continue
            if now.strftime("%H:%M") >= cfg["time"]:
                run_daily(today)
                print("[ssadmin] daily image bani:", today, flush=True)
                if cfg.get("reel") and reel_ready():
                    run_reel(today)
        except Exception as e:
            print("[ssadmin] daily image error:", e, flush=True)

# ---------------------------------------------------------------- http
def read_html():
    with open(os.path.join(HERE, "admin.html"), "rb") as f:
        return f.read()

class H(BaseHTTPRequestHandler):
    server_version = "SSAdmin/" + VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):
        pass

    def ip(self):
        return (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()

    def send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        for k, v in (extra or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def err(self, code, msg):
        self.send(code, {"error": msg})

    def cookie(self):
        c = SimpleCookie(self.headers.get("Cookie", ""))
        return c["ssa"].value if "ssa" in c else None

    def authed(self):
        return valid_session(self.cookie())

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 400000:
            raise ValueError("body bahut badi")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_PUT(self):
        self.route("PUT")

    def route(self, method):
        try:
            u = urllib.parse.urlparse(self.path)
            path, q = u.path, urllib.parse.parse_qs(u.query)
            if path == "/price" and method == "GET":
                return self.price(q)
            if path == "/lead" and method in ("GET", "POST"):
                g = lambda k, d="": (q.get(k) or [d])[0]
                if not hmac.compare_digest(g("key"), get_settings()["api_key"]):
                    return self.err(403, "key galat")
                try:
                    lid, new = add_lead(g("name"), g("contact"), g("ch", "instagram"), g("interest"), g("source"))
                except ValueError as e:
                    return self.err(400, str(e))
                return self.send(200, {"ok": True, "id": lid, "new": new})
            if path == "/rate-reel.mp4" and method == "GET":
                g = lambda k, d="": (q.get(k) or [d])[0]
                if not hmac.compare_digest(g("key"), get_settings()["api_key"]):
                    return self.err(403, "key galat")
                fs = [n for n in daily_files() if n.endswith("-reel.mp4")]
                if not fs:
                    return self.err(404, "reel abhi bani nahi")
                with open(os.path.join(DAILY_DIR, fs[0]), "rb") as f:
                    return self.send(200, f.read(), "video/mp4", [("Content-Disposition", "inline; filename=" + fs[0])])
            if path == "/rate-image-card" and method in ("GET", "POST"):
                g = lambda k, d="": (q.get(k) or [d])[0]
                key = get_settings()["api_key"]
                if not hmac.compare_digest(g("key"), key):
                    return self.err(403, "key galat")
                if not feed_fresh():
                    return self.send(200, manychat("Namaste! Abhi bhav update ho raha hai, thodi der baad 'bhav' likhein.", "instagram"))
                host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "201-18-204-13.sslip.io"
                url = "https://%s/rate-image.png?key=%s&fmt=%s&t=%d" % (host, key, g("fmt", "post") if g("fmt", "post") in ("post", "story", "square") else "post", int(time.time()))
                return self.send(200, {"version": "v2", "content": {"type": "instagram", "messages": [{"type": "image", "url": url}], "actions": [], "quick_replies": []}})
            if path == "/rate-image.jpg" and method == "GET":
                g = lambda k, d="": (q.get(k) or [d])[0]
                if not hmac.compare_digest(g("key"), get_settings()["api_key"]):
                    return self.err(403, "key galat")
                if g("fmt") == "cover":
                    import rateimage as _ri
                    _day = datetime.now(IST)
                    _cfg = effective_cfg(get_imgcfg(), _day.strftime("%Y-%m-%d"))
                    _im = _ri.render_cover(_cfg, "%d %s %d" % (_day.day, _day.strftime("%B").upper(), _day.year))
                    _buf = io.BytesIO(); _im.save(_buf, "JPEG", quality=92)
                    return self.send(200, _buf.getvalue(), "image/jpeg")
                if not feed_fresh():
                    return self.err(503, "rates abhi available nahi")
                from PIL import Image
                im = Image.open(io.BytesIO(make_image(g("fmt", "post")))).convert("RGB")
                buf = io.BytesIO(); im.save(buf, "JPEG", quality=92)
                return self.send(200, buf.getvalue(), "image/jpeg")
            if path == "/rate-image.png" and method == "GET":
                g = lambda k, d="": (q.get(k) or [d])[0]
                if not hmac.compare_digest(g("key"), get_settings()["api_key"]):
                    return self.err(403, "key galat")
                if not feed_fresh():
                    return self.err(503, "rates abhi available nahi")
                return self.send(200, make_image(g("fmt", "post")), "image/png")
            if path == "/admin/feed.txt" and method == "GET":
                if not feed_fresh():
                    return self.err(503, "feed abhi available nahi")
                return self.send(200, shop_feed_text().encode("utf-8"), "text/plain; charset=utf-8", [("Access-Control-Allow-Origin", "*")])
            if path == "/admin/manifest.webmanifest":
                m = {"name": "SS Jewellers Admin", "short_name": "SS Admin", "start_url": "/admin/", "scope": "/admin/", "display": "standalone",
                     "background_color": "#14110a", "theme_color": "#14110a",
                     "icons": [{"src": "/admin/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
                               {"src": "/admin/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}]}
                return self.send(200, m, "application/manifest+json")
            if path == "/admin/sw.js":
                return self.send(200, b"self.addEventListener('install',e=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));self.addEventListener('fetch',()=>{});", "application/javascript", [("Service-Worker-Allowed", "/admin/")])
            m2 = re.match(r"^/admin/icon-(192|512)\.png$", path)
            if m2:
                return self.send(200, app_icon(int(m2.group(1))), "image/png")
            if path in ("/admin", "/admin/"):
                return self.send(200, read_html(), "text/html; charset=utf-8")
            if path == "/admin/healthz":
                return self.send(200, {"ok": True, "version": VERSION})
            if not path.startswith("/admin/api/"):
                return self.err(404, "not found")
            ep = path[len("/admin/api"):]
            if ep == "/login" and method == "POST":
                return self.login()
            if not self.authed():
                return self.err(401, "login zaroori hai")
            if method != "GET" and self.headers.get("X-SSA") != "1":
                return self.err(403, "bad request")
            return self.api(method, ep, q)
        except ValueError as e:
            self.err(400, str(e))
        except RuntimeError as e:
            self.err(502, str(e))
        except Exception as e:
            print("[ssadmin] error:", repr(e), flush=True)
            self.err(500, "server error")

    # ---- login
    def login(self):
        ip = self.ip()
        with lock:
            f = fails.get(ip, [0, 0])
            if f[1] > time.time():
                return self.err(429, "bahut galat koshish, thodi der baad try karo")
        b = self.body()
        if check_pw(str(b.get("password", ""))):
            with lock:
                fails.pop(ip, None)
            tok = new_session()
            flags = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
            return self.send(200, {"ok": True}, extra=[("Set-Cookie", "ssa=%s; Path=/admin; HttpOnly; SameSite=Strict; Max-Age=%d%s" % (tok, SESSION_SECS, flags))])
        with lock:
            f = fails.get(ip, [0, 0])
            f[0] += 1
            if f[0] >= 5:
                f[1] = time.time() + 900
                f[0] = 0
            fails[ip] = f
        time.sleep(1)
        self.err(401, "password galat hai")

    # ---- public price endpoint (ManyChat)
    def price(self, q):
        g = lambda k, d="": (q.get(k) or [d])[0]
        if not hmac.compare_digest(g("key"), get_settings()["api_key"]):
            return self.err(403, "key galat")
        ch = g("ch", "whatsapp")
        pricing = get_pricing()
        if not feed_fresh():
            return self.send(200, manychat("Rate update ho rahe hain, thodi der baad try karein. 🙏", ch))
        try:
            if g("id"):
                p = next((x for x in pricing["products"] if str(x.get("id")) == g("id")), None)
                if not p:
                    return self.err(404, "product nahi mila")
                r = calc_price(p["weight"], p["purity"], p.get("making_type", "percent"), p.get("making_value", 0), pricing["gst"], pricing["round_total"])
                name = p.get("name")
            else:
                r = calc_price(g("weight", "0"), g("purity", "22K"), g("mtype", "percent"), g("mval", "0"), pricing["gst"], pricing["round_total"])
                name = g("name", "Item")
            if g("contact") or g("lead_name"):
                try:
                    add_lead(g("lead_name"), g("contact"), ch, name, g("source", "price"))
                except Exception:
                    pass
            return self.send(200, manychat(render_price(name, r, pricing), ch))
        except (ValueError, KeyError) as e:
            return self.err(400, str(e))

    # ---- authenticated api
    def api(self, method, ep, q):
        if ep == "/logout" and method == "POST":
            t = self.cookie()
            with lock:
                sessions.pop(t, None)
            return self.send(200, {"ok": True}, extra=[("Set-Cookie", "ssa=; Path=/admin; Max-Age=0")])
        if ep == "/status" and method == "GET":
            with lock:
                rows = [feed["rows"][i] for i in feed["order"] if i in feed["rows"]]
                st = {"src": feed.get("src", ""), "ok": feed["ok"], "age": round(time.time() - feed["ts"], 1) if feed["ts"] else None, "err": feed["err"]}
            s = get_settings()
            return self.send(200, {"feed": st, "rows": rows, "derived": derived(), "version": VERSION, "feed_url": FEED_URL,
                                   "github_token_set": bool(s["github_token"]), "github_repo": s["github_repo"],
                                   "push": jload("push_meta.json", None), "time": int(time.time())})
        if ep == "/history" and method == "GET":
            key = (q.get("k") or ["j22"])[0]
            rng = (q.get("range") or ["1d"])[0]
            if key not in SERIES:
                raise ValueError("galat series")
            rows = history(key, rng)
            step = max(1, len(rows) // 600)
            pts = [[t, v] for t, v in rows[::step]]
            if rows and (not pts or pts[-1][0] != rows[-1][0]):
                pts.append([rows[-1][0], rows[-1][1]])
            vs = [v for _, v in rows]
            return self.send(200, {"points": pts, "count": len(rows),
                                   "min": min(vs) if vs else None, "max": max(vs) if vs else None,
                                   "first": vs[0] if vs else None, "last": vs[-1] if vs else None})
        if ep == "/history.csv" and method == "GET":
            rng = (q.get("range") or ["7d"])[0]
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(["time"] + SERIES)
            c = db()
            rows = c.execute("SELECT ts,k,v FROM h WHERE ts>=? ORDER BY ts", (int(time.time()) - RANGES.get(rng, 604800),)).fetchall()
            c.close()
            by = {}
            for ts, k, v in rows:
                by.setdefault(ts, {})[k] = v
            for ts in sorted(by):
                w.writerow([datetime.fromtimestamp(ts, IST).strftime("%Y-%m-%d %H:%M:%S")] + [by[ts].get(k, "") for k in SERIES])
            return self.send(200, out.getvalue().encode("utf-8"), "text/csv; charset=utf-8",
                             [("Content-Disposition", "attachment; filename=rates-history-%s.csv" % rng)])
        if ep == "/config":
            if method == "GET":
                return self.send(200, {"config": load_config(), "push": jload("push_meta.json", None)})
            if method == "PUT":
                b = self.body()
                commit = save_config(b.get("config"), bool(b.get("push")), str(b.get("message", ""))[:100])
                return self.send(200, {"ok": True, "commit": commit})
        if ep == "/config/reload" and method == "POST":
            cfg, _ = gh_get_config()
            jsave(CONFIG_FILE, cfg)
            return self.send(200, {"config": cfg})
        if ep == "/config/versions" and method == "GET":
            return self.send(200, {"versions": sorted(os.listdir(os.path.join(DATA, "versions")), reverse=True)[:40]})
        if ep == "/config/restore" and method == "POST":
            n = str(self.body().get("name", ""))
            if not re.match(r"^config-\d{8}-\d{6}\.json$", n):
                raise ValueError("galat naam")
            with open(os.path.join(DATA, "versions", n), encoding="utf-8") as f:
                return self.send(200, {"config": json.load(f)})
        if ep == "/pricing":
            if method == "GET":
                return self.send(200, get_pricing())
            if method == "PUT":
                b = self.body()
                p = get_pricing()
                for k in ("gst", "round_total"):
                    if k in b:
                        v = float(b[k])
                        if not (0 <= v <= 100): raise ValueError(k + " galat")
                        p[k] = v
                if "bold_digits" in b: p["bold_digits"] = bool(b["bold_digits"])
                if "template" in b:
                    if not isinstance(b["template"], str) or not b["template"].strip() or len(b["template"]) > 1500:
                        raise ValueError("template 1-1500 akshar")
                    p["template"] = b["template"]
                if "products" in b:
                    prods = []
                    for x in b["products"][:200]:
                        pid = re.sub(r"[^A-Za-z0-9_-]", "", str(x.get("id", "")))[:20]
                        if not pid: raise ValueError("har product ka ID chahiye")
                        if str(x.get("purity", "")).upper() not in PURITY_KEY: raise ValueError("purity 24K/22K/18K/SILVER")
                        if x.get("making_type") not in ("percent", "per_gram", "flat"): raise ValueError("making type galat")
                        prods.append({"id": pid, "name": str(x.get("name", ""))[:80], "weight": float(x.get("weight", 0)),
                                      "purity": str(x["purity"]).upper(), "making_type": x["making_type"],
                                      "making_value": float(x.get("making_value", 0)), "note": str(x.get("note", ""))[:120]})
                    if len({x["id"] for x in prods}) != len(prods): raise ValueError("product ID duplicate hai")
                    p["products"] = prods
                jsave("pricing.json", p)
                return self.send(200, {"ok": True})
        if ep == "/calc" and method == "POST":
            b = self.body()
            p = get_pricing()
            r = calc_price(b.get("weight", 0), b.get("purity", "22K"), b.get("making_type", "percent"), b.get("making_value", 0), b.get("gst", p["gst"]), p["round_total"])
            r["text"] = render_price(b.get("name") or "Item", r, p)
            return self.send(200, r)
        if ep == "/pricing/preview" and method == "POST":
            b = self.body()
            p = get_pricing()
            p["template"] = str(b.get("template", p["template"]))
            p["bold_digits"] = bool(b.get("bold_digits", p["bold_digits"]))
            r = calc_price(b.get("weight", 10), b.get("purity", "22K"), b.get("making_type", "percent"), b.get("making_value", 10), b.get("gst", p["gst"]), p["round_total"])
            return self.send(200, {"text": render_price("Sample Item", r, p)})
        if ep == "/reply":
            if method == "GET":
                return self.send(200, get_reply())
            if method == "PUT":
                t = self.body().get("template")
                if not isinstance(t, str) or not t.strip() or len(t) > 1500:
                    raise ValueError("message 1-1500 akshar ka hona chahiye")
                jsave("reply.json", {"template": t})
                return self.send(200, {"ok": True})
        if ep == "/reply/preview" and method == "POST":
            return self.send(200, {"text": render_reply(str(self.body().get("template", "")))})
        if ep == "/image" and method == "GET":
            g = lambda k: (q.get(k) or [None])[0]
            b = {k: g(k) for k in ("theme", "heading", "note") if g(k) is not None}
            for k in ("show_18k", "show_silver"):
                if g(k) is not None: b[k] = g(k) == "1"
            data = make_image(g("fmt") or "post", clean_imgcfg(b, effective_cfg(get_imgcfg()) if g("auto") else None))
            ex = [("Content-Disposition", "attachment; filename=rate-%s-%s.png" % (g("fmt") or "post", datetime.now(IST).strftime("%Y-%m-%d")))] if g("dl") else []
            return self.send(200, data, "image/png", ex)
        if ep == "/imgcfg":
            if method == "GET":
                return self.send(200, {"cfg": get_imgcfg(), "ok": IMG_OK, "err": IMG_ERR, "state": jload("daily_state.json", None)})
            if method == "PUT":
                jsave("imgcfg.json", clean_imgcfg(self.body()))
                return self.send(200, {"ok": True})
        if ep == "/reelcfg":
            if method == "GET":
                c = get_reelcfg()
                return self.send(200, {"cfg": c, "default_script": reel.DEFAULT_SCRIPT if reel else {}, "eleven_key_set": bool(get_settings().get("eleven_key")), "smallest_key_set": bool(get_settings().get("smallest_key")), "pexels_key_set": bool(get_settings().get("pexels_key")),
                                      "bg": {"own": bg_files(BG_OWN), "stock": len(bg_files(BG_STOCK))}})
            if method == "PUT":
                jsave("reelcfg.json", clean_reelcfg(self.body()))
                return self.send(200, {"ok": True})
        if ep == "/eleven/voices" and method == "POST":
            k = get_settings().get("eleven_key", "")
            if not k:
                raise RuntimeError("pehle ElevenLabs key save karo")
            j = json.loads(eleven_req("/v1/voices", k))
            out = []
            for v in j.get("voices", []):
                lb = v.get("labels") or {}
                out.append({"id": v.get("voice_id"), "name": v.get("name"), "gender": lb.get("gender", ""), "accent": lb.get("accent", ""),
                            "use": lb.get("use_case", ""), "cat": v.get("category", "")})
            return self.send(200, {"voices": out})
        if ep == "/eleven/sample" and method == "GET":
            k = get_settings().get("eleven_key", "")
            vid = (q.get("voice") or [""])[0]
            if not k or not re.match(r"^[A-Za-z0-9]{10,40}$", vid):
                raise ValueError("key ya voice galat")
            body = json.dumps({"text": "नमस्कार! श्री एस एस ज्वेलर्स, जावरा में आपका स्वागत है।", "model_id": "eleven_multilingual_v2"}).encode()
            audio = eleven_req("/v1/text-to-speech/%s?output_format=mp3_44100_128" % vid, k, body, "audio/mpeg")
            return self.send(200, audio, "audio/mpeg")
        if ep == "/smallest/voices" and method == "POST":
            k = get_settings().get("smallest_key", "")
            if not k:
                raise RuntimeError("pehle Smallest key save karo")
            rq = urllib.request.Request("https://api.smallest.ai/waves/v1/lightning-v3.1-pro/get_voices", headers={"Authorization": "Bearer " + k})
            try:
                with urllib.request.urlopen(rq, timeout=30) as r:
                    j = json.loads(r.read().decode())
            except urllib.error.HTTPError as e:
                raise RuntimeError("Smallest %s: %s" % (e.code, e.read().decode("utf-8", "replace")[:120]))
            arr = j.get("voices") if isinstance(j, dict) else j
            out, allv = [], []
            for v in arr or []:
                tg = v.get("tags") or {}
                langs = tg.get("language") or tg.get("languages") or []
                if isinstance(langs, str): langs = [langs]
                row = {"id": v.get("voiceId") or v.get("voice_id") or v.get("id"), "name": v.get("displayName") or v.get("name") or "",
                       "gender": tg.get("gender", ""), "accent": tg.get("accent", "")}
                if not row["id"]: continue
                allv.append(row)
                if any(str(x).lower().startswith("hi") for x in langs): out.append(row)
            return self.send(200, {"voices": out or allv, "hindi_only": bool(out)})
        if ep == "/smallest/sample" and method == "GET":
            k = get_settings().get("smallest_key", "")
            vid = (q.get("voice") or [""])[0]
            if not k or not re.match(r"^[A-Za-z0-9_\-]{2,80}$", vid):
                raise ValueError("key ya voice galat")
            body = json.dumps({"text": "\u0928\u092e\u0938\u094d\u0915\u093e\u0930! \u0936\u094d\u0930\u0940 \u090f\u0938 \u090f\u0938 \u091c\u094d\u0935\u0947\u0932\u0930\u094d\u0938, \u091c\u093e\u0935\u0930\u093e \u092e\u0947\u0902 \u0906\u092a\u0915\u093e \u0938\u094d\u0935\u093e\u0917\u0924 \u0939\u0948\u0964 \u0906\u091c \u0915\u093e \u0932\u093e\u0907\u0935 \u092d\u093e\u0935\u0964", "voice_id": vid, "model": "lightning_v3.1_pro", "language": "hi", "sample_rate": 24000, "output_format": "wav"}).encode()
            rq = urllib.request.Request("https://api.smallest.ai/waves/v1/tts", data=body, method="POST", headers={"Authorization": "Bearer " + k, "Content-Type": "application/json", "Accept": "audio/wav"})
            try:
                with urllib.request.urlopen(rq, timeout=40) as r:
                    audio = r.read()
            except urllib.error.HTTPError as e:
                raise RuntimeError("Smallest %s: %s" % (e.code, e.read().decode("utf-8", "replace")[:120]))
            return self.send(200, audio, "audio/wav")
        if ep == "/bgclip/upload" and method == "POST":
            _bgdirs()
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > BG_MAX_BYTES:
                raise ValueError("file 250 MB se chhoti ho")
            raw = os.path.join(BG_OWN, "upload_%d.tmp" % int(time.time() * 1000))
            left = n
            try:
                with open(raw, "wb") as f:
                    while left > 0:
                        b = self.rfile.read(min(1 << 20, left))
                        if not b: raise ValueError("upload adhura raha")
                        f.write(b); left -= len(b)
                name = "clip_%s.mp4" % datetime.now(IST).strftime("%Y%m%d_%H%M%S")
                bg_norm(raw, os.path.join(BG_OWN, name))
            finally:
                try: os.remove(raw)
                except OSError: pass
            return self.send(200, {"ok": True, "name": name, "own": bg_files(BG_OWN)})
        if ep == "/bgclip/delete" and method == "POST":
            nm = str(self.body().get("name", ""))
            if not re.match(r"^clip_\d{8}_\d{6}\.mp4$", nm): raise ValueError("naam galat")
            try: os.remove(os.path.join(BG_OWN, nm))
            except OSError: pass
            return self.send(200, {"ok": True, "own": bg_files(BG_OWN)})
        if ep == "/bgclip/file" and method == "GET":
            nm = (q.get("name") or [""])[0]
            if not re.match(r"^clip_\d{8}_\d{6}\.mp4$", nm) or not os.path.exists(os.path.join(BG_OWN, nm)): raise ValueError("clip nahi mili")
            with open(os.path.join(BG_OWN, nm), "rb") as f:
                return self.send(200, f.read(), "video/mp4")
        if ep == "/bgclip/stock" and method == "POST":
            k = get_settings().get("pexels_key", "")
            if not k: raise RuntimeError("pehle Pexels key save karo")
            return self.send(200, {"ok": True, "added": pexels_fetch(k, 3), "stock": len(bg_files(BG_STOCK))})
        if ep == "/reel/run" and method == "POST":
            if not reel_ready():
                raise RuntimeError("Reel ke liye ffmpeg chahiye (installer chalao)")
            return self.send(200, {"ok": True, "started": run_reel()})
        if ep == "/reel/status" and method == "GET":
            return self.send(200, {**reel_state, "ready": reel_ready(), "last": jload("reel_state.json", None)})
        if ep == "/daily" and method == "GET":
            return self.send(200, {"files": daily_files()[:30]})
        if ep == "/daily/run" and method == "POST":
            return self.send(200, {"ok": True, "day": run_daily()})
        if ep.startswith("/daily/") and method == "GET":
            n = ep[len("/daily/"):]
            if n not in daily_files():
                return self.err(404, "file nahi mili")
            with open(os.path.join(DAILY_DIR, n), "rb") as f:
                mt = "video/mp4" if n.endswith(".mp4") else "image/png"
                disp = "inline" if (q.get("inline") or [""])[0] else "attachment; filename=" + n
                return self.send(200, f.read(), mt, [("Content-Disposition", disp)])
        if ep == "/leads" and method == "GET":
            st = (q.get("status") or [""])[0]
            rows, counts, today = list_leads(st)
            return self.send(200, {"leads": rows, "counts": counts, "today": today, "statuses": LEAD_STATUS})
        if ep == "/leads.csv" and method == "GET":
            rows, _, _ = list_leads(None, 5000)
            out = io.StringIO(); w = csv.writer(out)
            w.writerow(["time", "name", "contact", "channel", "interest", "source", "status", "note"])
            for r in rows:
                w.writerow([datetime.fromtimestamp(r["ts"], IST).strftime("%Y-%m-%d %H:%M")] + [r[k] for k in ("name", "contact", "channel", "interest", "source", "status", "note")])
            return self.send(200, out.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8", [("Content-Disposition", "attachment; filename=leads.csv")])
        if ep == "/leads/add" and method == "POST":
            b = self.body()
            lid, new = add_lead(b.get("name"), b.get("contact"), b.get("channel", "walk-in"), b.get("interest"), b.get("source", "manual"))
            return self.send(200, {"ok": True, "id": lid})
        m = re.match(r"^/leads/(\d+)$", ep)
        if m and method == "PUT":
            b = self.body()
            c = ldb()
            if "status" in b:
                if b["status"] not in LEAD_STATUS: raise ValueError("status galat")
                c.execute("UPDATE leads SET status=? WHERE id=?", (b["status"], int(m.group(1))))
            if "note" in b:
                c.execute("UPDATE leads SET note=? WHERE id=?", (str(b["note"])[:300], int(m.group(1))))
            c.commit(); c.close()
            return self.send(200, {"ok": True})
        if ep == "/igpost":
            s0 = get_settings()
            if method == "GET":
                c = get_igpost()
                return self.send(200, {"cfg": c, "token_set": bool(s0.get("ig_token")), "user_id": s0.get("ig_user_id", "")})
            if method == "PUT":
                b = self.body()
                s0 = get_settings()
                if "token" in b and str(b["token"]).strip():
                    t = str(b["token"]).strip()
                    if not re.match(r"^[A-Za-z0-9_\-]{20,600}$", t): raise ValueError("token ka format galat")
                    s0["ig_token"] = t
                if "user_id" in b:
                    u = str(b["user_id"]).strip()
                    if u and not re.match(r"^\d{5,25}$", u): raise ValueError("Instagram user id sirf number hoti hai")
                    s0["ig_user_id"] = u
                save_settings(s0)
                c = get_igpost()
                if "enabled" in b: c["enabled"] = bool(b["enabled"])
                if "time" in b:
                    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(b["time"])): raise ValueError("time HH:MM ho")
                    c["time"] = b["time"]
                if "fmt" in b:
                    if b["fmt"] not in ("post", "story", "square"): raise ValueError("fmt post/story/square")
                    c["fmt"] = b["fmt"]
                if "caption" in b:
                    c["caption"] = str(b["caption"])[:2000]
                if "reel" in b: c["reel"] = bool(b["reel"])
                if "reel_time" in b:
                    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(b["reel_time"])): raise ValueError("reel time HH:MM ho")
                    c["reel_time"] = b["reel_time"]
                jsave("igpost.json", {k: v for k, v in c.items() if k in DEFAULT_IGPOST or k in ("last_date", "last_result", "tries", "last_try", "reel_last_date", "reel_tries", "reel_last_try")})
                return self.send(200, {"ok": True})
        if ep == "/igpost/test-reel" and method == "POST":
            rid = ig_reel_now(self.headers.get("X-Forwarded-Host") or self.headers.get("Host"))
            c = get_igpost(); c["last_result"] = "test reel ok " + datetime.now(IST).strftime("%H:%M") + " id " + str(rid)
            ig_save(c)
            return self.send(200, {"ok": True, "id": rid})
        if ep == "/igpost/test" and method == "POST":
            pid = ig_publish_now(self.headers.get("X-Forwarded-Host") or self.headers.get("Host"))
            c = get_igpost(); c["last_result"] = "test ok " + datetime.now(IST).strftime("%H:%M") + " id " + str(pid)
            jsave("igpost.json", {k: v for k, v in c.items() if k in DEFAULT_IGPOST or k in ("last_date", "last_result", "tries", "last_try", "reel_last_date", "reel_tries", "reel_last_try")})
            return self.send(200, {"ok": True, "id": pid})
        if ep == "/settings":
            s = get_settings()
            if method == "GET":
                return self.send(200, {"api_key": s["api_key"], "github_token_set": bool(s["github_token"]),
                                       "github_repo": s["github_repo"], "github_branch": s["github_branch"],
                                       "eleven_key_set": bool(s.get("eleven_key")), "markup": {k: s["calc"][k] for k in ("g24_add", "silver_add", "mk_step")}, "backup_feeds": s["backup_feeds"], "feed_events": jload("feed_events.json", [])[-8:]})
            if method == "PUT":
                b = self.body()
                if "github_token" in b:
                    s["github_token"] = str(b["github_token"]).strip()
                if "github_repo" in b:
                    if not re.match(r"^[\w.-]+/[\w.-]+$", str(b["github_repo"])): raise ValueError("repo owner/name ho")
                    s["github_repo"] = b["github_repo"]
                if "github_branch" in b:
                    if not re.match(r"^[\w./-]+$", str(b["github_branch"])): raise ValueError("branch galat")
                    s["github_branch"] = b["github_branch"]
                if "smallest_key" in b:
                    sk = str(b["smallest_key"]).strip()
                    if sk and not re.match(r"^[A-Za-z0-9_\-\.]{16,200}$", sk): raise ValueError("Smallest key ka format galat")
                    s["smallest_key"] = sk
                if "pexels_key" in b:
                    pk = str(b["pexels_key"]).strip()
                    if pk and not re.match(r"^[A-Za-z0-9_\-]{20,120}$", pk): raise ValueError("Pexels key ka format galat")
                    s["pexels_key"] = pk
                if "eleven_key" in b:
                    ek = str(b["eleven_key"]).strip()
                    if ek and not re.match(r"^[A-Za-z0-9_\-]{20,120}$", ek): raise ValueError("ElevenLabs key ka format galat")
                    s["eleven_key"] = ek
                if "markup" in b:
                    mk = b["markup"]
                    for k, lo, hi in (("g24_add", -5000, 5000), ("silver_add", -20000, 20000), ("mk_step", 1, 1000)):
                        if k in mk:
                            v = float(mk[k])
                            if not (lo <= v <= hi): raise ValueError("%s %d se %d ke beech ho" % (k, lo, hi))
                            s["calc"][k] = v
                if "backup_feeds" in b:
                    bf = [str(u).strip() for u in (b["backup_feeds"] or []) if str(u).strip()]
                    if len(bf) > 3 or any(not re.match(r"^https://[^\s]+$", u) for u in bf):
                        raise ValueError("max 3 backup link, sab https:// se shuru")
                    s["backup_feeds"] = bf
                if b.get("regen_api_key"):
                    s["api_key"] = secrets.token_hex(8)
                save_settings(s)
                return self.send(200, {"ok": True, "api_key": s["api_key"]})
        if ep == "/github/test" and method == "POST":
            s = get_settings()
            if not s["github_token"]:
                raise RuntimeError("token set nahi hai")
            j = gh_request("GET", "/repos/{repo}", s["github_token"])
            perm = (j.get("permissions") or {})
            return self.send(200, {"ok": True, "repo": j.get("full_name"), "push": bool(perm.get("push"))})
        if ep == "/password" and method == "POST":
            b = self.body()
            if not check_pw(str(b.get("old", ""))):
                raise ValueError("purani password galat hai")
            n = str(b.get("new", ""))
            if len(n) < 8:
                raise ValueError("nayi password kam se kam 8 akshar ki ho")
            jsave("auth.json", hash_pw(n), private=True)
            with lock:
                sessions.clear()
            return self.send(200, {"ok": True})
        return self.err(404, "not found")

def main():
    load_lastgood()
    threading.Thread(target=feed_loop, daemon=True).start()
    threading.Thread(target=record_loop, daemon=True).start()
    threading.Thread(target=daily_loop, daemon=True).start()
    threading.Thread(target=ig_loop, daemon=True).start()
    srv = ThreadingHTTPServer((HOST, PORT), H)
    srv.daemon_threads = True
    print("[ssadmin] v%s chalu: %s:%d data=%s" % (VERSION, HOST, PORT, DATA), flush=True)
    srv.serve_forever()

if __name__ == "__main__":
    main()
