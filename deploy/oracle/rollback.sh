#!/usr/bin/env bash
# Undo the Cloud 360 showcase on the Oracle VPS: stop only cloud360-showcase, restore prometheus.yml from the
# newest backup, move our rules/dashboard files into the backup folder (nothing is deleted) and close the Funnel.
set -euo pipefail
APP=/home/ubuntu/cloud360
OBS=/home/ubuntu/infra-observability
LAST=$(ls -1d "$APP"/backups/*/ | sort | head -n 1)   # the first deploy holds the original prometheus.yml
cd "$APP"
sudo -n docker compose -p cloud360 --env-file .env down
cp -p "$LAST/prometheus.yml" "$OBS/prometheus/prometheus.yml"
mkdir -p "$APP/backups/rolled-back"
[ -f "$OBS/prometheus/rules/cloud360.yml" ] && mv "$OBS/prometheus/rules/cloud360.yml" "$APP/backups/rolled-back/"
[ -f "$OBS/grafana/dashboards/cloud360-showcase.json" ] && mv "$OBS/grafana/dashboards/cloud360-showcase.json" "$APP/backups/rolled-back/"
curl -fsS -X POST http://127.0.0.1:9090/-/reload
sudo -n tailscale funnel --https=8443 off || true
echo "rolled back using $LAST"
