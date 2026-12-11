# rate_server.py (ManyChat /rate) mein bhi 24K sona aur chandi par panel wala markup lagata hai. Dobara chalane par kuch nahi badalta.
import shutil, sys
F = "/opt/rateserver/rate_server.py"
s = open(F, encoding="utf-8").read()
if "_mk_r(" in s:
    print("markup pehle se hai"); sys.exit(0)
if "def build_text(r):" not in s:
    print("build_text nahi mila (pehle patch_rateserver.py chalao)"); sys.exit(1)
shutil.copy(F, F + ".bak_markup")
helper = '''def _mk_r(r):
    # panel (settings.json) ka markup: 24K aur chandi par jodo, phir round figure
    try:
        import json as _j
        with open("/opt/ssadmin/data/settings.json", encoding="utf-8") as _f:
            c = _j.load(_f).get("calc", {})
        ga, sa, st = float(c.get("g24_add", 100)), float(c.get("silver_add", 200)), float(c.get("mk_step", 50)) or 1
        r = dict(r)
        r["gold24"] = round((r["gold24"] + ga) / st) * st
        r["silver"] = round((r["silver"] + sa) / st) * st
    except Exception:
        pass
    return r


'''
s = s.replace("def build_text(r):\n", helper + "def build_text(r):\n    r = _mk_r(r)\n", 1)
open(F, "w", encoding="utf-8").write(s)
print("markup patched")
