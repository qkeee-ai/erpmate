#!/usr/bin/env bash
# Deploy the eval fault seam to the dev-erp container. Run on dxaipi from the repo root. Idempotent: it copies
# plugins/qkeee-erp/qkeee_erp/core/client.py only when the container copy differs, and says so.
#   bash evals/scripts/deploy_fault_seam.sh             # copy if different
#   bash evals/scripts/deploy_fault_seam.sh --restart   # also restart the container (the gateway reloads the plugin)
# `hermes chat -q` starts a fresh process per turn, so the eval needs no restart. The seam is OFF unless a turn sets
# QKEEE_ERP_FAULT_INJECT (the eval does that only for cases with `fault:`).
set -euo pipefail
cd "$(dirname "$0")/../.."
C="${EVAL_CONTAINER:-dev-erp}"
SRC=plugins/qkeee-erp/qkeee_erp/core/client.py
DST=/opt/data/profiles/dev-erp/plugins/qkeee-erp/qkeee_erp/core/client.py
if docker exec "$C" cat "$DST" | cmp -s - "$SRC"; then
  echo "[EXISTS] $C:$DST already matches $SRC"
else
  docker cp "$SRC" "$C:$DST"
  docker exec -u root "$C" chown hermes "$DST" 2>/dev/null || true
  echo "[COPIED] $SRC -> $C:$DST"
fi
if [ "${1:-}" = "--restart" ]; then docker restart "$C" && echo "[RESTARTED] $C"; fi
