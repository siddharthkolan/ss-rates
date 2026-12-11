#!/bin/bash
# VPS par root se chalao:  ADMIN_PASSWORD='...' bash install.sh   (dobara chalane par sirf code update hota hai)
set -e
BASE=https://raw.githubusercontent.com/siddharthkolan/ss-rates/main/admin
mkdir -p /opt/ssadmin/data /opt/ssadmin/assets
python3 -c "import PIL" 2>/dev/null || PYTHONPATH=/opt/ssadmin/lib python3 -c "import PIL" 2>/dev/null || python3 - <<'PY'
import json, urllib.request, zipfile, io, os
d = json.load(urllib.request.urlopen("https://pypi.org/pypi/pillow/json", timeout=30))
u = [f["url"] for f in d["urls"] if f["filename"].endswith("manylinux_2_28_x86_64.whl") and "-cp312-cp312-" in f["filename"]][0]
os.makedirs("/opt/ssadmin/lib", exist_ok=True)
zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(u, timeout=120).read())).extractall("/opt/ssadmin/lib")
print("pillow wheel installed")
PY
cd /opt/ssadmin
id ssadmin >/dev/null 2>&1 || useradd -r -s /usr/sbin/nologin ssadmin
curl -fsSL "$BASE/ssadmin.py?x=$(date +%s)" -o ssadmin.py
curl -fsSL "$BASE/admin.html?x=$(date +%s)" -o admin.html
curl -fsSL "$BASE/rateimage.py?x=$(date +%s)" -o rateimage.py
curl -fsSL "$BASE/reel.py?x=$(date +%s)" -o reel.py
if ! command -v ffmpeg >/dev/null 2>&1 && [ ! -x /opt/ssadmin/bin/ffmpeg ]; then
  mkdir -p /opt/ssadmin/bin /tmp/ffx
  if curl -fsSL https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz | tar -xJ -C /tmp/ffx --wildcards '*/ffmpeg' '*/ffprobe'; then
    cp /tmp/ffx/*/ffmpeg /tmp/ffx/*/ffprobe /opt/ssadmin/bin/ && chmod 755 /opt/ssadmin/bin/*
    echo "ffmpeg installed"
  else
    echo "FFMPEG DOWNLOAD FAIL"
  fi
  rm -rf /tmp/ffx
fi
for f in Lora-Variable.ttf Poppins-Bold.ttf Poppins-Medium.ttf Poppins-Regular.ttf Poppins-Light.ttf logo.png; do
  curl -fsSL "$BASE/assets/$f" -o "assets/$f"
done
python3 -m py_compile ssadmin.py rateimage.py reel.py
chown -R ssadmin:ssadmin /opt/ssadmin
chmod 755 /opt/ssadmin /opt/ssadmin/data
cat > /etc/systemd/system/ssadmin.service <<'EOF'
[Unit]
Description=SS Jewellers admin panel
After=network-online.target
[Service]
User=ssadmin
WorkingDirectory=/opt/ssadmin
EnvironmentFile=-/opt/ssadmin/env
ExecStart=/usr/bin/python3 /opt/ssadmin/ssadmin.py
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
EOF
if [ -n "$ADMIN_PASSWORD" ] && [ ! -f data/auth.json ]; then
  printf 'ADMIN_PASSWORD=%s\n' "$ADMIN_PASSWORD" > env; chown root:ssadmin env; chmod 640 env
fi
CF=/etc/caddy/Caddyfile
for R in rate-image rate-reel lead; do
  grep -q "handle /$R" $CF || sed -i "s|handle /price\* {|handle /$R* {\n reverse_proxy 127.0.0.1:8090\n }\n handle /price* {|" $CF
done
caddy validate --config $CF >/dev/null 2>&1 && systemctl reload caddy && echo "caddy ok"
if [ -f /opt/rateserver/rate_server.py ]; then
  curl -fsSL "$BASE/patch_markup.py?x=$(date +%s)" -o /tmp/patch_markup.py && python3 /tmp/patch_markup.py && systemctl restart rateserver
fi
systemctl daemon-reload
systemctl enable ssadmin >/dev/null 2>&1
systemctl restart ssadmin
sleep 3
rm -f env
systemctl is-active ssadmin
curl -s http://127.0.0.1:8090/admin/healthz; echo
