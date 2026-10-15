#!/bin/bash
# restart only the jellyplex_server process (presence/publisher/prober untouched)
export PMS_TLS_BUNDLE=/Users/chris.chiappone/scratch/pms-re/tls_bundle_full.pem
cd "$(dirname "$0")"
pkill -f "jellyplex_server.py"
sleep 1
nohup /usr/bin/python3 jellyplex_server.py >> logs/server.log 2>&1 &
sleep 2
pgrep -fl jellyplex_server.py
