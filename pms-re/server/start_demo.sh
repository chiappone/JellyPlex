#!/bin/bash
# start_demo.sh — bring up the full fake-only demo stack (state doc §0a run-list).
# Parses identities/tokens from ../secrets/CREDENTIALS.md. Logs go to logs/.
# Stop everything with stop_demo.sh. Assumes the pms-re container is STOPPED.
set -e
cd "$(dirname "$0")"
CREDS=../secrets/CREDENTIALS.md
T_TOK=$(grep -m1 'Identity T server token' "$CREDS" | grep -oE '[A-Za-z0-9_-]{18,24}' | tail -1)
D_TOK=$(grep -m1 'Identity D' "$CREDS" | grep -oE '[A-Za-z0-9_-]{18,24}' | tail -1)
T_CID=7713ec7d54a616a4f10822788f89ed8316319730
D_CID=4309177f7e777e5818a1945d703aadfb57658597
ACCT=3501679
mkdir -p logs
export PMS_TLS_BUNDLE=/Users/chris.chiappone/scratch/pms-re/tls_bundle_full.pem
PY=/usr/bin/python3

# fake server (HTTP+TLS dual, SNI dual-cert T+D)
nohup "$PY" jellyplex_server.py >> logs/server.log 2>&1 &
sleep 1

# presence (SSE). T via best-region POP host (live test path), D via round-robin .tv
nohup "$PY" pubsub_client.py $ACCT $T_CID "$T_TOK" jellyplex-T --minutes 1440 --host pubsub01.pop.fmt.plex.bz >> logs/presence_T.log 2>&1 &
nohup "$PY" pubsub_client.py $ACCT $D_CID "$D_TOK" jellyplex-D --minutes 1440 >> logs/presence_D.log 2>&1 &

# LAN-only raw publish, every 5 min (Android native resolver rule)
nohup "$PY" connection_publisher.py $T_CID "$T_TOK" --minutes 1440 >> logs/conn_T.log 2>&1 &
nohup "$PY" connection_publisher.py $D_CID "$D_TOK" --minutes 1440 >> logs/conn_D.log 2>&1 &

# PMS reachability heartbeat (suspected cloud index/token-injection trigger)
nohup "$PY" connectivity_prober.py $T_CID "$T_TOK" --minutes 1440 >> logs/probe_T.log 2>&1 &
nohup "$PY" connectivity_prober.py $D_CID "$D_TOK" --minutes 1440 >> logs/probe_D.log 2>&1 &

sleep 3
echo "running: $(pgrep -fl 'jellyplex_server|pubsub_client|connection_publisher|connectivity_prober' | wc -l | tr -d ' ') procs"
echo "server answers: $(curl -s --max-time 5 http://127.0.0.1:32400/identity | grep -o 'machineIdentifier="[^"]*"' | head -1)"
