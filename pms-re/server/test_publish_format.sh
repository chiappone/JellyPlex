#!/bin/bash
# test_publish_format.sh — §0a round 5 controlled experiment:
# Fake serves T on :32400 but publishes the CONTAINER'S EXACT connection set:
#   Connection[][uri]=http://127.0.0.1:32400&Connection[][uri]=http://172.17.0.2:32400
# D keeps the normal LAN-only publish as control. Watch jellyplex.log for
# peer=172.105.19.43 tokenized /library/sections.
set -e
cd "$(dirname "$0")"
CREDS=../secrets/CREDENTIALS.md
T_TOK=$(grep -m1 'Identity T server token' "$CREDS" | grep -oE '[A-Za-z0-9_-]{18,24}' | tail -1)
D_TOK=$(grep -m1 'Identity D' "$CREDS" | grep -oE '[A-Za-z0-9_-]{18,24}' | tail -1)
T_CID=7713ec7d54a616a4f10822788f89ed8316319730
D_CID=4309177f7e777e5818a1945d703aadfb57658597
ACCT=3501679
PY=/usr/bin/python3   # signed interpreter — homebrew python gets LAN/firewall DROPPED (see state doc §7)
mkdir -p logs

# 1) the container-exact publisher loop (every 5 min, both URIs in ONE PUT, headers byte-exact per capture)
cat > /tmp/pub_T_loopback.py <<'EOF'
import time, urllib.parse, urllib.request
CID="7713ec7d54a616a4f10822788f89ed8316319730"; TOKEN="<T-TOKEN-PLACEHOLDER>"
H={"User-Agent":"PlexMediaServer/1.43.4.10903-e5521bd8c","Accept":"*/*","Accept-Encoding":"gzip",
   "X-Plex-Version":"1.43.4.10903-e5521bd8c","X-Plex-Provides":"server","X-Plex-Platform":"Linux",
   "X-Plex-Product":"Plex Media Server","X-Plex-Platform-Version":"6.12.69-linuxkit",
   "X-Plex-Device":"Docker Container","X-Plex-Model":"aarch64","X-Plex-Device-Vendor":"Docker",
   "X-Plex-Client-Identifier":CID,"X-Plex-Device-Name":"17c204a97253"}
q=urllib.parse.urlencode([("Connection[][uri]","http://127.0.0.1:32400"),
                          ("Connection[][uri]","http://172.17.0.2:32400"),
                          ("httpsEnabled","1"),("httpsRequired","0"),("dnsRebindingProtection","0")])
while True:
    req=urllib.request.Request(f"https://servers.plex.tv/devices/{CID}?{q}&X-Plex-Token={TOKEN}",method="PUT",headers=H,data=b"")
    try: print(time.strftime("%H:%M:%S"),"publish(loopback+bridge) ->", urllib.request.urlopen(req,timeout=15).status, flush=True)
    except Exception as e: print(time.strftime("%H:%M:%S"),"FAIL",e, flush=True)
    time.sleep(300)
EOF
sed -i '' "s/<T-TOKEN-PLACEHOLDER>/$T_TOK/" /tmp/pub_T_loopback.py

( nohup "$PY" /tmp/pub_T_loopback.py                >> logs/pf_pubT.log 2>&1 & )
sleep 1
( nohup "$PY" jellyplex_server.py                   >> logs/pf_server.log 2>&1 & )
sleep 2
( nohup "$PY" pubsub_client.py $ACCT $T_CID "$T_TOK" jellyplex-T --minutes 240 --host pubsub01.pop.fmt.plex.bz >> logs/pf_presence_T.log 2>&1 & )
( nohup "$PY" pubsub_client.py $ACCT $D_CID "$D_TOK" jellyplex-D --minutes 240 >> logs/pf_presence_D.log 2>&1 & )
( nohup "$PY" connection_publisher.py $D_CID "$D_TOK" 192.168.69.21 --device-name scriptedD --minutes 240 >> logs/pf_conn_D.log 2>&1 & )
( nohup "$PY" connectivity_prober.py $T_CID "$T_TOK" --minutes 240 >> logs/pf_probe_T.log 2>&1 & )

sleep 5
echo "procs: $(pgrep -fl 'jellyplex_server|pubsub_client|connection_publisher|connectivity_prober|pub_T_loopback' | wc -l | tr -d ' ')"
echo "server: $(curl -s --max-time 5 http://127.0.0.1:32400/identity | head -c 100)"
echo "pubT  : $(tail -1 logs/pf_pubT.log)"
