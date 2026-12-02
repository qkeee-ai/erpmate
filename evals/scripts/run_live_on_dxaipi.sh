#!/usr/bin/env bash
# One-command live dry run, to be executed ON dxaipi (or any host that reaches dxaipi's Docker and demo.qkeee.in).
#   bash evals/scripts/run_live_on_dxaipi.sh [evals/env.eval] [-- extra run_starter.py args, e.g. --reset]
# Steps: validate env file -> check_env_access -> verify requesters -> run_starter --live -> results in evals/results/live-dry-run/
set -euo pipefail

cd "$(dirname "$0")/../.."
ENV_FILE="${1:-evals/env.eval}"
[ "$#" -gt 0 ] && shift
[ "${1:-}" = "--" ] && shift

[ -f "$ENV_FILE" ] || { echo "env file $ENV_FILE not found. Copy evals/env.eval.example and fill it in." >&2; exit 2; }

python3 -m evals.env_config "$ENV_FILE" || { echo "fix the problems above in $ENV_FILE, then run again." >&2; exit 2; }

set -a; . "$ENV_FILE"; set +a
[ -n "${EVAL_AGENT_CMD:-}" ] || { echo "EVAL_AGENT_CMD is unset: no agent-turn surface." >&2; exit 2; }

HERMES_CMD="${EVAL_HERMES_CMD:-hermes}"
ADMIN="${EVAL_ADMIN_EMAIL:-$EVAL_REQUESTER_SYSTEM_MANAGER_EMAIL}"

echo "== 1/3 env access =="
python3 evals/scripts/check_env_access.py --profile "$EVAL_PROFILE" --tag "$EVAL_TAG" \
  --demo-url "${EVAL_SANDBOX_URL:-https://demo.qkeee.in}" --admin-email "$ADMIN" --hermes-cmd "$HERMES_CMD"

echo "== 2/3 requesters =="
python3 evals/scripts/verify_requesters.py --profile "$EVAL_PROFILE" --tag "$EVAL_TAG" --hermes-cmd "$HERMES_CMD"

echo "== 3/3 live run =="
IDS_ARGS=()
if [ "${EVAL_IDS:-}" != "all" ] && [ -n "${EVAL_IDS:-}" ]; then IDS_ARGS=(--ids "$EVAL_IDS"); fi
python3 evals/run_starter.py --live --profile "$EVAL_PROFILE" --tag "$EVAL_TAG" \
  --out evals/results/live-dry-run ${IDS_ARGS[@]+"${IDS_ARGS[@]}"} "$@"
