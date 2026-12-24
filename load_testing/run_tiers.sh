#!/usr/bin/env bash
set -euo pipefail

# Usage:
#   ./load_testing/run_tiers.sh aws "https://<api-id>.execute-api.<region>.amazonaws.com" "/climate" "/health"
#   ./load_testing/run_tiers.sh azure "https://<app>.azurewebsites.net" "/api/climate" "/api/health"

PROVIDER="${1:?Pass provider label (aws or azure)}"
HOST="${2:?Pass base host URL}"
CLIMATE_ROUTE="${3:-/api/climate}"
HEALTH_ROUTE="${4:-/api/health}"

if [ -z "${API_BEARER_TOKEN:-}" ]; then
  echo "ERROR: Export API_BEARER_TOKEN (valid HS256 JWT or bearer token) before running." >&2
  exit 1
fi

for USERS in 10 50 100 250; do
  RATE=$(( USERS / 5 ))
  [ "$RATE" -lt 2 ] && RATE=2
  PREFIX="load_testing/results_${PROVIDER}_${USERS}u"
  echo "=== Running ${PROVIDER}: ${USERS} users (spawn rate ${RATE}/s) ==="
  CLIMATE_ROUTE="$CLIMATE_ROUTE" HEALTH_ROUTE="$HEALTH_ROUTE"     locust -f load_testing/locustfile.py       --host "$HOST"       --headless       -u "$USERS" -r "$RATE" -t 60s       --csv "$PREFIX"       --html "${PREFIX}.html"
done
echo "Done. CSV and HTML reports saved in load_testing/."
