#!/bin/sh
set -eu

cat > /usr/share/nginx/html/config.js <<EOF
window.AGENT_API_CONFIG = {
  apiBase: "${FRONTEND_API_BASE:-/}",
  apiKey: "${FRONTEND_API_KEY:-}",
  siteId: "${FRONTEND_SITE_ID:-HFHYZHEMSV3}",
  userId: "${FRONTEND_USER_ID:-frontend_user}"
};
EOF

nginx -g "daemon off;"
