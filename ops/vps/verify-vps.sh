#!/usr/bin/env bash
set -Eeuo pipefail
failures=0
for url in https://boniluan.com/health https://finpulse.boniluan.com/api/v1/health https://sitio.boniluan.com/health https://lume.boniluan.com/ https://relay.boniluan.com/ https://vigil.boniluan.com/livez https://grafana.boniluan.com/api/health https://status.boniluan.com/; do
  code=$(curl --silent --show-error --max-time 15 -o /dev/null -w '%{http_code}' "$url") || code=000
  printf '%s %s\n' "$code" "$url"
  if [[ "$url" == https://vigil.boniluan.com/livez ]]; then
    [[ "$code" == 401 ]] || failures=$((failures+1))
  else
    [[ "$code" == 200 ]] || failures=$((failures+1))
  fi
done
for container in finpulse-api-1 finpulse-collector-1 finpulse-scheduler-1; do
  docker exec "$container" php -r 'if (PHP_VERSION_ID < 80512 || PHP_VERSION_ID >= 80600) exit(1); echo PHP_VERSION," upload_progress=",ini_get("session.upload_progress.enabled"),"\n";' || failures=$((failures+1))
done
docker exec vigil-vigil-api-1 curl --fail --silent http://127.0.0.1:8080/readyz >/dev/null || failures=$((failures+1))
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
exit "$((failures>0))"
