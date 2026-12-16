#!/bin/sh
# Operate only the loopback compose project. No public reverse proxy.
set -eu
umask 077
cd "$(dirname "$0")"
export OWNER_UID="$(id -u)" OWNER_GID="$(id -g)"
export FLEX_CONFIG="${FLEX_CONFIG:-$PWD/private/flex.json}"
export REVIEW_PORT="${REVIEW_PORT:-8792}"
compose_private() { docker compose -f compose.loopback.yaml "$@"; }
case "${1:-}" in
  test)
    docker run --rm --network none --read-only --tmpfs /tmp:rw,noexec,nosuid,size=32m,mode=1777 \
      --user "$OWNER_UID:$OWNER_GID" -v "$PWD/app:/app:ro" -w /app python:3.12-slim \
      sh -ec 'python -B test_sync.py && python -B test_daily.py'
    ;;
  verify|backfill|start)
    test -s "$FLEX_CONFIG" || { echo "Missing private Flex configuration" >&2; exit 1; }
    mkdir -p runtime/daily/site
    compose_private config --quiet
    case "$1" in
      verify) compose_private run --rm --no-deps updater python -B preflight.py ;;
      backfill)
        test -s runtime/daily/private/account.sha256 || { echo 'Run verify first' >&2; exit 1; }
        compose_private run --rm --no-deps updater python -B -u service.py --once ;;
      start)
        test -s runtime/daily/private/success && test -s runtime/daily/site/current/charts.html || {
          echo 'Run backfill and verify its result before starting' >&2; exit 1; }
        compose_private run --rm --no-deps updater python -B -c 'import service; service.health()'
        compose_private up -d
        ;;
    esac
    ;;
  status) compose_private ps ;;
  stop) compose_private stop ;;
  *) echo 'Usage: sh run-private.sh test|verify|backfill|start|status|stop' >&2; exit 2 ;;
esac
