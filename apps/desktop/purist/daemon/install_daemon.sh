#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
RUNTIME_DIR="${OMNISYSTEM_RUNTIME_DIR:-$REPO_ROOT/.runtime}"
PORT="${OMNISYSTEM_PORT:-7788}"

CONFIG_DIR="${HOME}/.config/jarvos"
SYSTEMD_DIR="${HOME}/.config/systemd/user"

mkdir -p "${CONFIG_DIR}" "${SYSTEMD_DIR}"

cat > "${CONFIG_DIR}/daemon.env" <<EOF
JARVOS_REPO_ROOT=${REPO_ROOT}
PYTHONPATH=${REPO_ROOT}/src
OMNISYSTEM_RUNTIME_DIR=${RUNTIME_DIR}
OMNISYSTEM_PORT=${PORT}
EOF

cp "$(dirname "${BASH_SOURCE[0]}")/jarvos-api.service" "${SYSTEMD_DIR}/jarvos-api.service"

systemctl --user daemon-reload
systemctl --user enable --now jarvos-api.service

echo "JarvOS API service installed."
echo "Runtime dir: ${RUNTIME_DIR}"
echo "Port: ${PORT}"
