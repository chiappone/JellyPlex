#!/bin/bash
# ab_start.sh — §0a round-4 A/B: real PMS container keeps identity T on :32400,
# fake stack runs identity D ONLY on :32401 with byte-exact PMS publish headers.
# Both live simultaneously with peer-IP logging on the fake side.
set -e
cd "$(dirname "$0")"
CREDS=../secrets/CREDENTIALS.md
D_TOK=$(grep -m1 'Identity D' "$CREDS" | grep -oE '[A-Za-z0-9_-]{18,24}' | tail -1)
D_CID=4309177f7e777e5818a1945d703aadfb57658597
ACCT=3501679
mkdir -p logs

nohup /usr/bin/python3 jellyplex_server.py 32401 >> logs/ab_server_D.log 2>&1 &
sleep 1
nohup /usr/bin/python3 pubsub_client.py $ACCT $D_CID "$D_TOK" jellyplex-D --minutes 1440 >> logs/ab_presence_D.log 2>&1 &
nohup /usr/bin/python3 connection_publisher.py $D_CID "$D_TOK" 192.168.69.21 --port 32401 --device-name scriptedD --minutes 1440 >> logs/ab_conn_D.log 2>&1 &
nohup /usr/bin/python3 connectivity_prober.py $D_CID "$D_TOK" --minutes 1440 >> logs/ab_probe_D.log 2>&1 &

sleep 6
echo "procs up: $(pgrep -fl 'jellyplex_server|pubsub_client|connection_publisher|connectivity_prober' | wc -l | tr -d ' ')"
echo "server :32401 -> $(curl -s --max-time 5 http://127.0.0.1:32401/identity | head -c 120)"
echo "presence: $(tail -1 logs/ab_presence_D.log | cut -c1-110)"
echo "publish : $(tail -1 logs/ab_conn_D.log | cut -c1-110)"
echo "probe   : $(tail -1 logs/ab_probe_D.log | cut -c1-110)"
