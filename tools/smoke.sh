#!/usr/bin/env bash
# Quick check of a deployed service:  bash tools/smoke.sh https://nw.example.com
set -uo pipefail
URL="${1:?usage: smoke.sh BASE_URL}"; URL="${URL%/}"
fail=0
check() { # name expected_status actual_status body
  if [ "$2" = "$3" ]; then echo "PASS $1 ($3) $4"; else echo "FAIL $1 expected $2 got $3: $4"; fail=1; fi
}
out=$(curl -sS -m 10 -w '\n%{http_code}' "$URL/health"); check health 200 "${out##*$'\n'}" "${out%$'\n'*}"
out=$(curl -sS -m 10 -w '\n%{http_code}' -H 'content-type: application/json' -d '{bad' "$URL/decide")
check malformed 400 "${out##*$'\n'}" "${out%$'\n'*}"
SID="SMOKE-$(date +%s)"
body=$(python3 -c "import json,sys;d=json.load(open(sys.argv[1]))['deliveries'][0]['event'];d['session_id']=sys.argv[2];print(json.dumps(d))" \
  "$(dirname "$0")/../tests/scenarios/night0.json" "$SID")
out=$(curl -sS -m 10 -w '\n%{http_code}' -H 'content-type: application/json' -d "$body" "$URL/decide")
check session_start 200 "${out##*$'\n'}" "${out%$'\n'*}"
exit $fail
