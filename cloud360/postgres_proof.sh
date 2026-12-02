set -euo pipefail
umask 077
runtime=
bin=$(realpath -m "$1")
if [[ "${2:-}" = bootstrap ]]; then
    d=$(mktemp -d /dev/shm/cloud360-pg-runtime.XXXXXXXX)
    mkdir "$d/extracted"
    runtime="$d"
    uris=$(apt-get download --print-uris postgresql-16 postgresql-client-16 libpq5)
    while read -r url filename size checksum; do
        url=$(printf '%s' "$url" | tr -d "'")
        curl -fsSL --connect-timeout 10 --max-time 90 "https://${url#http://}" > "$d/$filename"
        printf '%s  %s\n' "${checksum#SHA512:}" "$d/$filename" | sha512sum -c - >&2
    done <<< "$uris"
    for pkg in "$d"/*.deb; do dpkg-deb --fsys-tarfile "$pkg" | tar -xf - -C "$d/extracted"; done
    export LD_LIBRARY_PATH="$d/extracted/usr/lib/x86_64-linux-gnu"
    b="$d/extracted/usr/lib/postgresql/16/bin"

    bin="$b"
fi
work=$(mktemp -d /dev/shm/cloud360-pg-proof.XXXXXXXX)
cluster="$work/cluster"
mkdir "$work/socket"
unset PGHOSTADDR PGSERVICE PGSERVICEFILE PGPASSWORD PGPASSFILE PGOPTIONS PGSSLMODE
export PGHOST="$work/socket" PGPORT=5432 PGUSER=cloud360 PGDATABASE=postgres
psq() { "$bin/psql" -X -q -v ON_ERROR_STOP=1 "$@"; }
cleanup() {
    local rc=$?
    if [[ -f "$cluster/postmaster.pid" ]]; then
        "$bin/pg_ctl" -D "$cluster" -w -m fast stop >&2 || rc=1
    fi
    if [[ "$rc" = 0 && "$work" = /dev/shm/cloud360-pg-proof.* && "$(realpath "$work")" = "$work" ]]; then
        rm -rf -- "$work"
    else
        printf 'Diagnostic directory: %s\n' "$work" >&2
    fi
    if [[ -n "$runtime" && "$runtime" = /dev/shm/cloud360-pg-runtime.* && "$(realpath "$runtime")" = "$runtime" ]]; then
        rm -rf -- "$runtime"
    fi
    exit "$rc"
}
trap cleanup EXIT
"$bin/initdb" -D "$cluster" -U "$PGUSER" -A trust --no-locale -E UTF8 >&2
"$bin/pg_ctl" -D "$cluster" -l "$work/server.log" -w -o "-k $PGHOST -c listen_addresses=''" start >&2
[[ $(psq -Atc 'SHOW listen_addresses') = "" ]]
psq -c 'CREATE DATABASE customer360'
psq -d customer360 <<'SQL'
BEGIN;
CREATE TABLE purchases (
    tenant_id text NOT NULL,
    event_id bigint NOT NULL,
    customer_id bigint NOT NULL,
    amount_minor bigint NOT NULL CHECK (amount_minor >= 0),
    PRIMARY KEY (tenant_id, event_id)
);
INSERT INTO purchases
SELECT 'tenant-' || (n % 4), n, n % 5000, n % 3000
FROM generate_series(1, 40000) AS g(n);
COMMIT;
ANALYZE purchases;
SQL
lookup="SELECT SUM(amount_minor) FROM purchases WHERE tenant_id = 'tenant-0' AND customer_id = 44"
benchmark() {
    psq -At -d customer360 -c "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) $lookup" > "$1"
}
benchmark "$work/before.json"
migration='CREATE INDEX purchases_customer ON purchases (tenant_id, customer_id)'
psq -d customer360 -c "$migration"
benchmark "$work/after.json"
grep -q purchases_customer "$work/after.json"
psq -d customer360 -c 'DROP INDEX purchases_customer'
[[ $(psq -At -d customer360 -c "SELECT to_regclass('purchases_customer') IS NULL") = t ]]
psq -d customer360 -c "$migration"
[[ $(psq -At -d customer360 -c "SELECT to_regclass('purchases_customer') IS NOT NULL") = t ]]
"$bin/pg_dump" -Fc -f "$work/snapshot.dump" -d customer360
psq -c 'CREATE DATABASE restored'
"$bin/pg_restore" --exit-on-error -d restored "$work/snapshot.dump"
csv_hash() {
    psq -d "$1" -c 'COPY (SELECT * FROM purchases ORDER BY tenant_id,event_id) TO STDOUT WITH CSV' |
        sha256sum | cut -d ' ' -f 1
}
original=$(csv_hash customer360)
restored=$(csv_hash restored)
[[ "$original" = "$restored" ]]
rows=$(psq -At -d restored -c 'SELECT COUNT(*) FROM purchases')
[[ "$rows" = 40000 ]]
time_ms() { awk -F ': ' '/"Execution Time"/ {gsub(/,/, "", $2); print $2}' "$1"; }
backup=$(sha256sum "$work/snapshot.dump" | cut -d ' ' -f 1)
version=$(psq -Atc 'SHOW server_version_num')
printf '{"status":"PASS","version_num":%s,"rows":%s,"csv_sha256":"%s","backup_sha256":"%s","before_ms":%s,"after_ms":%s}\n' \
    "$version" "$rows" "$original" "$backup" "$(time_ms "$work/before.json")" "$(time_ms "$work/after.json")"
