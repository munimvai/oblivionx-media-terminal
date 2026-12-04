#!/bin/sh
set -eu

# Start the local PO-token provider. Docker patches its listener to 127.0.0.1
# because this release accepts --port but has no --host CLI option.
node /opt/bgutil-ytdlp-pot-provider/server/build/main.js --port 4416 >/tmp/bgutil-provider.log 2>&1 &
PROVIDER_PID=$!
trap 'kill "$PROVIDER_PID" 2>/dev/null || true' EXIT INT TERM

# Wait for the provider socket before accepting app traffic.
attempt=0
until curl --silent --output /dev/null http://127.0.0.1:4416/ping; do
    attempt=$((attempt + 1))
    if [ "$attempt" -ge 30 ]; then
        echo "BgUtils PO-token provider failed to start:"
        cat /tmp/bgutil-provider.log
        exit 1
    fi
    sleep 1
done

cd /app
exec gunicorn app:app --bind "0.0.0.0:${PORT:-10000}" --workers 1 --threads 8 --timeout 120 --graceful-timeout 30 --keep-alive 5 --access-logfile - --error-logfile -
