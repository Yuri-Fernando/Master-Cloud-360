#!/bin/sh
# Chaos probe (PR-25): one INSERT per cycle into pg-dbre, one line per attempt.
# Wall-clock times come from `docker logs --timestamps`, not from this script.
# Bounded: stops after PROBE_SECONDS; each attempt is capped by PGCONNECT_TIMEOUT and `timeout`.
table="${PROBE_TABLE:-chaos_probe}"
end=$(( $(date +%s) + ${PROBE_SECONDS:-60} ))
seq=0
while [ "$(date +%s)" -lt "$end" ]; do
  seq=$((seq + 1))
  if timeout 3 psql -X -q -v ON_ERROR_STOP=1 -c "INSERT INTO ${table}(seq) VALUES (${seq})" >/dev/null 2>&1; then
    echo "OK ${seq}"
  else
    echo "FAIL ${seq}"
  fi
  sleep "${PROBE_INTERVAL:-0.1}"
done
echo "DONE ${seq}"
