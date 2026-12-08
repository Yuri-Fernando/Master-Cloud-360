#!/usr/bin/env bash
# Deploy the Cloud 360 showcase on the Oracle VPS. Run on the VPS from /home/ubuntu/cloud360 after the
# owner machine uploaded bundle/ (tools/oracle_showcase.py does it). Idempotent. It never stops, recreates or
# updates any container other than cloud360-showcase, never edits firewall/OCI/Tailscale serve, and backs up
# the only shared file it edits (prometheus.yml) before touching it.
set -euo pipefail
APP=/home/ubuntu/cloud360
OBS=/home/ubuntu/infra-observability
TS=$(date -u +%Y%m%dT%H%M%SZ)
BACKUP="$APP/backups/$TS"
cd "$APP"
test -f .env && test -d bundle && test -f compose.yaml
mkdir -p "$BACKUP"

# 1. Prometheus: back up, append the cloud360 job once, validate, roll back on error, hot reload (no restart).
cp -p "$OBS/prometheus/prometheus.yml" "$BACKUP/prometheus.yml"
cp -p "$OBS/prometheus/prometheus.yml" "$OBS/prometheus/prometheus.yml.bak.cloud360.$TS"
if ! grep -q "job_name: cloud360" "$OBS/prometheus/prometheus.yml"; then
  cat observability/prometheus-job.yml >> "$OBS/prometheus/prometheus.yml"
fi
[ -f "$OBS/prometheus/rules/cloud360.yml" ] && cp -p "$OBS/prometheus/rules/cloud360.yml" "$BACKUP/"
install -m 0644 observability/cloud360-rules.yml "$OBS/prometheus/rules/cloud360.yml"
if ! sudo -n docker exec obs-prometheus promtool check config /etc/prometheus/prometheus.yml >/dev/null; then
  cp -p "$BACKUP/prometheus.yml" "$OBS/prometheus/prometheus.yml"
  rm -f "$OBS/prometheus/rules/cloud360.yml"
  echo "promtool rejected the config: restored the backup" >&2
  exit 1
fi

# 2. Grafana: a new dashboard file in the existing provisioning folder (only our own file is replaced).
[ -f "$OBS/grafana/dashboards/cloud360-showcase.json" ] && cp -p "$OBS/grafana/dashboards/cloud360-showcase.json" "$BACKUP/"
install -m 0644 observability/cloud360-showcase.json "$OBS/grafana/dashboards/cloud360-showcase.json"

# 3. The isolated compose project.
sudo -n docker compose -p cloud360 --env-file .env up -d --build --remove-orphans
for i in $(seq 1 30); do
  state=$(sudo -n docker inspect -f '{{.State.Health.Status}}' cloud360-showcase 2>/dev/null || echo starting)
  [ "$state" = healthy ] && break
  sleep 2
done
echo "health=$state"
[ "$state" = healthy ]

# 4. Reload Prometheus now that the target exists (lifecycle API on loopback).
curl -fsS -X POST http://127.0.0.1:9090/-/reload
echo "backup=$BACKUP"
