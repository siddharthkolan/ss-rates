#!/bin/bash
# VPS par root se: ADMIN_PASSWORD='...' bash setup_vps.sh
set -e
BASE=https://raw.githubusercontent.com/siddharthkolan/ss-rates/main/admin
cd /tmp
curl -fsSL "$BASE/install.sh?x=$(date +%s)" -o ssadmin_install.sh
bash ssadmin_install.sh
# rate_server: reply template support
curl -fsSL "$BASE/patch_rateserver.py?x=$(date +%s)" -o patch_rateserver.py
python3 patch_rateserver.py
python3 -m py_compile /opt/rateserver/rate_server.py
systemctl restart rateserver
# Caddy: /admin aur /price admin panel ko, baaki purane rate server ko
CF=/etc/caddy/Caddyfile
if ! grep -q 8090 $CF; then
  cp $CF $CF.bak_admin
  cat > $CF <<'EOF'
201-18-204-13.sslip.io {
    handle /admin* {
        reverse_proxy 127.0.0.1:8090
    }
    handle /price* {
        reverse_proxy 127.0.0.1:8090
    }
    handle {
        reverse_proxy 127.0.0.1:8080
    }
}
EOF
  if caddy validate --config $CF >/dev/null 2>&1; then systemctl reload caddy; echo "caddy ok"; else cp $CF.bak_admin $CF; echo "CADDY VALIDATE FAIL - purana wapas"; fi
fi
sleep 2
echo "rate_server:"; systemctl is-active rateserver
curl -s "https://201-18-204-13.sslip.io/admin/healthz"; echo
