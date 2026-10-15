#!/bin/bash
# stop_demo.sh — stop the full fake-only demo stack started by start_demo.sh.
cd "$(dirname "$0")"
pkill -f jellyplex_server.py || true
pkill -f pubsub_client.py    || true
pkill -f connection_publisher.py || true
pkill -f connectivity_prober.py  || true
sleep 1
echo "remaining: $(pgrep -fl 'jellyplex_server|pubsub_client|connection_publisher|connectivity_prober' | wc -l | tr -d ' ') procs"
