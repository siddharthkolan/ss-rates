# rate_server.py: sab bhav 50 ke nazdeeki figure par, aadha ho to upar (155625 -> 155650). Dobara chalane par kuch nahi badalta.
import shutil, sys
F = "/opt/rateserver/rate_server.py"
s = open(F, encoding="utf-8").read()
if "_rhu(" in s:
    print("pehle se patched"); sys.exit(0)
shutil.copy(F, F + ".bak_round50")
a1 = 'round(gj * K22 / 100.0) * 100'
a2 = 'round(gj * K18 / 100.0) * 100'
b1 = 'round((r["gold24"] + ga) / st) * st'
b2 = 'round((r["silver"] + sa) / st) * st'
for x in (a1, a2, b1, b2):
    if x not in s:
        print("nahi mila:", x); sys.exit(1)
s = s.replace(a1, '_rhu(gj * K22, 50)').replace(a2, '_rhu(gj * K18, 50)')
s = s.replace(b1, '_rhu(r["gold24"] + ga, st)').replace(b2, '_rhu(r["silver"] + sa, st)')
helper = '''def _rhu(x, st):
    import math
    return math.floor(float(x) / st + 0.5) * st


'''
assert "def _mk_r(r):" in s
s = s.replace("def _mk_r(r):", helper + "def _mk_r(r):", 1)
open(F, "w", encoding="utf-8").write(s)
print("round50 patched")
