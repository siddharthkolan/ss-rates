# rate_server.py ko reply.json (admin panel se badla hua message) padhna sikhata hai. Dobara chalane par kuch nahi badalta.
import re, shutil, sys
F = "/opt/rateserver/rate_server.py"
s = open(F, encoding="utf-8").read()
if "_build_text_default" in s:
    print("pehle se patched"); sys.exit(0)
shutil.copy(F, F + ".bak_admin")
assert "def build_text(r):" in s and "def fallback_text():" in s
s = s.replace("def build_text(r):", "def _build_text_default(r):", 1)
new = '''def build_text(r):
    # admin panel ka reply template (/opt/ssadmin/data/reply.json) ho to wahi, warna purana message
    try:
        import json as _j
        with open("/opt/ssadmin/data/reply.json", encoding="utf-8") as _f:
            t = _j.load(_f).get("template")
        if isinstance(t, str) and t.strip():
            vals = {"date": datetime.now(IST).strftime("%d %b, %I:%M %p"),
                    "g24": bold('\\u20b9' + inr(r['gold24'])), "j22": bold('\\u20b9' + inr(r['jewel22'])),
                    "j18": bold('\\u20b9' + inr(r['jewel18'])), "silver": bold('\\u20b9' + inr(r['silver']))}
            for k, v in vals.items():
                t = t.replace("{" + k + "}", v)
            return t
    except Exception:
        pass
    return _build_text_default(r)


'''
s = s.replace("def fallback_text():", new + "def fallback_text():", 1)
open(F, "w", encoding="utf-8").write(s)
print("patched")
