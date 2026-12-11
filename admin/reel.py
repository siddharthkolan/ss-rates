# Roz ka animated reel (1080x1920, Hindi awaaz). Pillow + ffmpeg chahiye. TTS: Google translate_tts (free, unofficial).
import os, io, math, subprocess, tempfile, shutil, struct, wave, urllib.request, urllib.parse
from PIL import Image, ImageDraw, ImageChops
import rateimage as ri

HERE = os.path.dirname(os.path.abspath(__file__))
FPS = 24
SPEED = 1.2  # awaaz ki raftaar
W, H = 1080, 1920

ONES = ("शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस इक्कीस बाईस तेईस चौबीस पच्चीस "
        "छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चौवालीस "
        "पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ "
        "पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी अस्सी इक्यासी बयासी "
        "तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पंचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे").split()
MONTHS = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()
assert len(ONES) == 100

def hindi_num(n):
    n = int(round(n))
    if n == 0:
        return ONES[0]
    parts = []
    for unit, name in ((10000000, "करोड़"), (100000, "लाख"), (1000, "हज़ार"), (100, "सौ")):
        q, n = divmod(n, unit)
        if q:
            parts.append(ONES[q] + " " + name)
    if n:
        parts.append(ONES[n])
    return " ".join(parts)

def script(rates, day, cfg):
    """[(key, text)] - har vaakya ke hisaab se card aata hai."""
    d, m = day.day, MONTHS[day.month - 1]
    seg = [("intro", "नमस्कार! श्री एस एस ज्वेलर्स, जावरा। आज %s %s का भाव।" % (hindi_num(d), m))]
    seg.append(("g24", "सोना चौबीस कैरेट, %s रुपये।" % hindi_num(rates["g24"])))
    seg.append(("j22", "ज्वेलरी बाईस कैरेट, %s रुपये।" % hindi_num(rates["j22"])))
    if cfg.get("show_18k", True):
        seg.append(("j18", "ज्वेलरी अठारह कैरेट, %s रुपये।" % hindi_num(rates["j18"])))
    if cfg.get("show_silver", True):
        seg.append(("silver", "चाँदी, %s रुपये किलो।" % hindi_num(rates["silver"])))
    seg.append(("outro", "भाव हर पल बदलते हैं। पक्का भाव दुकान पर पूछें।"))
    return seg

def ffbin(name):
    for p in (os.path.join(HERE, "bin", name), "/opt/ssadmin/bin/" + name):
        if os.path.exists(p):
            return p
    return shutil.which(name)

def have_ffmpeg():
    return bool(ffbin("ffmpeg") and ffbin("ffprobe"))

def tts(text, path):
    """Google translate_tts (hi). True = ban gayi. Kisi bhi gadbad par False (reel bina awaaz ke banegi)."""
    try:
        q = urllib.parse.urlencode({"ie": "UTF-8", "q": text, "tl": "hi", "client": "tw-ob", "ttsspeed": "1"})
        req = urllib.request.Request("https://translate.google.com/translate_tts?" + q, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = r.read()
        if len(data) < 1500:
            return False
        open(path, "wb").write(data)
        return True
    except Exception:
        return False

def duration(path):
    out = subprocess.run([ffbin("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path],
                         capture_output=True, text=True, timeout=30).stdout.strip()
    return float(out)

def chime(path, dur=1.2):
    """Halki 'ting' awaaz (khud bani, koi copyright nahi)."""
    sr = 22050
    n = int(sr * dur)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        fr = bytearray()
        for i in range(n):
            t = i / sr
            v = (math.sin(2 * math.pi * 1318 * t) * 0.6 + math.sin(2 * math.pi * 1976 * t) * 0.25 + math.sin(2 * math.pi * 659 * t) * 0.3) * math.exp(-t * 4.5)
            v *= min(1.0, t * 200)
            fr += struct.pack("<h", int(max(-1, min(1, v)) * 9000))
        w.writeframes(bytes(fr))

def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3

def build_layers(rates, cfg, when):
    cfg = dict(cfg)
    rows = []
    base = ri.render("story", rates, cfg, when, skip_rows=True, rows_out=rows)
    full = ri.render("story", rates, cfg, when)
    cards = []
    for (y, ch, label) in rows:
        crop = full.crop((0, y - 4, W, y + ch + 4))
        mask = Image.new("L", crop.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([78, 4, W - 78, ch + 4], radius=22, fill=255)
        cards.append({"y": y - 4, "img": crop, "label": label, "mask": mask})
    return base, cards

def make_reel(rates, cfg, when, day, out_path, voice=True, progress=None):
    """Return dict(ok, voice, seconds). Kai minute CPU le sakta hai."""
    if not have_ffmpeg():
        raise RuntimeError("ffmpeg install nahi hai")
    tmp = tempfile.mkdtemp(prefix="reel_")
    try:
        segs = script(rates, day, cfg)
        # --- awaaz
        wavs, durs, voiced = [], [], True
        for i, (key, text) in enumerate(segs):
            mp3 = os.path.join(tmp, "s%d.mp3" % i)
            if voice and tts(text, mp3):
                try:
                    fast = os.path.join(tmp, "f%d.wav" % i)
                    subprocess.run([ffbin("ffmpeg"), "-y", "-v", "error", "-i", mp3, "-filter:a", "atempo=%.2f" % SPEED, "-ar", "44100", "-ac", "1", fast], check=True, timeout=60)
                    durs.append(duration(fast)); wavs.append(fast); continue
                except Exception:
                    pass
            voiced = False
            break
        if not voiced:
            wavs, durs = [], [3.0] + [2.6] * (len(segs) - 2) + [4.0]
        gap = 0.12
        starts, t = [], 0.4
        for d in durs:
            starts.append(t)
            t += d + gap
        total = t + 0.8
        # --- audio track
        audio = None
        if voiced:
            parts = []
            for i, w in enumerate(wavs):
                parts += ["-i", w]
            filt = "".join("[%d:a]adelay=%d|%d,apad[a%d];" % (i, int(starts[i] * 1000), int(starts[i] * 1000), i) for i in range(len(wavs)))
            filt += "".join("[a%d]" % i for i in range(len(wavs))) + "amix=inputs=%d:normalize=0,atrim=0:%.2f[v]" % (len(wavs), total)
            audio = os.path.join(tmp, "voice.wav")
            subprocess.run([ffbin("ffmpeg"), "-y", "-v", "error"] + parts + ["-filter_complex", filt, "-map", "[v]", "-ar", "44100", "-ac", "1", audio], check=True, timeout=120)
        # chime mix
        # --- frames
        base, cards = build_layers(rates, cfg, when)
        card_start = {}
        keymap = ["g24", "j22", "j18", "silver"]
        order = [k for k in keymap if any(s[0] == k for s in segs)]
        for ci, k in enumerate(order):
            if ci < len(cards):
                card_start[ci] = starts[[s[0] for s in segs].index(k)] + 0.05
        band = Image.linear_gradient("L").rotate(90).resize((260, 8))
        band = band.resize((260, 400))
        n = int(total * FPS)
        cmd = [ffbin("ffmpeg"), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-"]
        if audio:
            cmd += ["-i", audio]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p", "-r", str(FPS)]
        if audio:
            cmd += ["-c:a", "aac", "-b:a", "128k", "-shortest"]
        cmd += ["-movflags", "+faststart", out_path]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for f in range(n):
                t = f / FPS
                fade = ease(t / 0.7)
                frame = base.convert("RGBA")
                for ci, c in enumerate(cards):
                    s0 = card_start.get(ci, 1e9)
                    a = ease((t - s0) / 0.55)
                    if a <= 0:
                        continue
                    lay = c["img"].convert("RGBA")
                    # shimmer
                    sh = (t - s0 - 0.35) / 0.9
                    if 0 <= sh <= 1:
                        x = int(-260 + sh * (W + 260))
                        glow = Image.new("L", c["img"].size, 0)
                        glow.paste(band.resize((260, c["img"].height)), (x, 0))
                        glow = ImageChops.multiply(glow, c["mask"]).point(lambda v: int(v * 0.22))
                        lay.paste(Image.new("RGB", lay.size, (255, 236, 170)), (0, 0), glow)
                    if a < 1:
                        lay.putalpha(lay.getchannel("A").point(lambda v, a=a: int(v * a)))
                    frame.alpha_composite(lay, (0, c["y"] + int((1 - a) * 46)))
                frame = frame.convert("RGB")
                # halka zoom (Ken Burns) + shuruaati fade
                z = 1.0 + 0.035 * (t / total)
                zw, zh = int(W * z), int(H * z)
                frame = frame.resize((zw, zh), Image.BILINEAR).crop(((zw - W) // 2, (zh - H) // 2, (zw - W) // 2 + W, (zh - H) // 2 + H))
                if fade < 1:
                    frame = Image.blend(Image.new("RGB", (W, H), (0, 0, 0)), frame, fade)
                p.stdin.write(frame.tobytes())
                if progress and f % 24 == 0:
                    progress(f / n)
            p.stdin.close()
            err = p.stderr.read().decode("utf-8", "replace")
            if p.wait() != 0:
                raise RuntimeError("ffmpeg fail: " + err[-200:])
        finally:
            if p.poll() is None:
                p.kill()
        return {"ok": True, "voice": voiced, "seconds": round(total, 1)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
