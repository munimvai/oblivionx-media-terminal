#!/bin/sh
set -eu

# Start the local, unauthenticated PO-token provider on loopback only.
cd /opt/bgutil-ytdlp-pot-provider/server/node_modules
deno run --allow-env --allow-net --allow-ffi=. --allow-read=. ../src/main.ts >/tmp/bgutil-provider.log 2>&1 &
PROVIDER_PID=$!
trap 'kill "$PROVIDER_PID" 2>/dev/null || true' EXIT INT TERM

# Wait for the provider socket before accepting app traffic.
attempt=0
until curl --silent --output /dev/null http://127.0.0.1:4416/; do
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
