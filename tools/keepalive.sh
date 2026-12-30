#!/usr/bin/env bash
# Daily ping so the free Supabase project is not paused for inactivity (it pauses after about 7 quiet days).
# Sends a few real database requests with the public key from pwa/config.js. No secrets, nothing is written.
#   1. rpc/keepalive  - select now(); exists once the last block of supabase/schema.sql has been run
#   2. exam_docs      - a read as a signed-out visitor; Postgres answers "permission denied", which is still a query
#   3. auth settings  - the sign-in service
# Fails only when the project does not answer at all (paused, deleted or unreachable).
set -u
cfg="$(dirname "$0")/../pwa/config.js"
url=$(grep -o "url:'[^']*'" "$cfg" | cut -d"'" -f2)
key=$(grep -o "key:'[^']*'" "$cfg" | cut -d"'" -f2)
[ -n "$url" ] && [ -n "$key" ] || { echo "could not read pwa/config.js"; exit 1; }
req() { # name, method, path, body
  local code
  code=$(curl -sS -o /tmp/keepalive.out -w '%{http_code}' --max-time 30 -X "$2" "$url$3" \
    -H "apikey: $key" -H "Authorization: Bearer $key" -H 'Content-Type: application/json' ${4:+-d "$4"}) || code=000
  echo "$1: HTTP $code $(head -c 200 /tmp/keepalive.out 2>/dev/null)"
  echo "$code"  > /tmp/keepalive.code
}
answered=0
req "keepalive rpc" POST /rest/v1/rpc/keepalive '{}';            c1=$(cat /tmp/keepalive.code)
req "exam_docs read" GET '/rest/v1/exam_docs?select=k&limit=1';  c2=$(cat /tmp/keepalive.code)
req "auth settings" GET /auth/v1/settings;                       c3=$(cat /tmp/keepalive.code)
for c in "$c1" "$c2" "$c3"; do
  case "$c" in 200|204|401|403|404) answered=$((answered+1));; esac
done
[ "$c1" = 200 ] || echo "note: rpc/keepalive is not set up yet (run the last block of supabase/schema.sql once)."
if [ "$answered" -lt 2 ]; then
  echo "Supabase did not answer. The project may be paused: open the Supabase dashboard and press Resume."
  exit 1
fi
echo "Supabase answered $answered of 3 requests."
