#!/usr/bin/env bash
# The ONE re-seed command, to run on dxaipi from the repo root. It pipes seed_fixtures.py into the dev-erp container,
# where the ADMIN key pair already is, so no credential leaves the container. Extra arguments go to the script.
#   bash evals/scripts/seed_fixtures.sh --apply      # seed (safe to repeat)
#   bash evals/scripts/seed_fixtures.sh              # read-only plan
#   bash evals/scripts/seed_fixtures.sh --verify     # compare live data with the recorded truth
#   bash evals/scripts/seed_fixtures.sh --rollback --apply
# Optional: EVAL_CONTAINER (default dev-erp), EVAL_REQUESTER_*_EMAIL (override the default requester emails).
set -euo pipefail
cd "$(dirname "$0")/../.."
ENVS=()
for v in EVAL_TAG EVAL_REQUESTER_HR_MANAGER_EMAIL EVAL_REQUESTER_ACCOUNTS_USER_EMAIL EVAL_REQUESTER_NO_PERMISSION_EMAIL \
         EVAL_REQUESTER_SYSTEM_MANAGER_EMAIL EVAL_REQUESTER_UNKNOWN_IDENTITY_EMAIL; do
  [ -n "${!v:-}" ] && ENVS+=(-e "$v=${!v}")
done
exec docker exec -i -u hermes ${ENVS[@]+"${ENVS[@]}"} "${EVAL_CONTAINER:-dev-erp}" python3 - "$@" < evals/scripts/seed_fixtures.py
