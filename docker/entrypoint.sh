#!/usr/bin/env bash
set -euo pipefail

mkdir -p "${CONFIG_DIR:-/config}" "${CONFIG_DIR:-/config}/manga_covers" /data/{library,downloads,staging,quarantine} /run
umask "${UMASK:-000}"

exec /usr/bin/supervisord -c /etc/supervisor/mangapilot.conf
