#!/usr/bin/env python3
"""connectivity_prober.py — replay PMS's reachability heartbeat.

Captured byte-exact from the pms-re container (events.jsonl 2026-10-14): PMS
constantly PUTs
  PUT https://servers.plex.tv/api/servers/<cid>/connectivity?X-Plex-Token=<serverToken>&asyncIdentifier=<fresh-uuid4>
with the standard X-Plex server header set and NO body. This is believed to be
what tells the cloud a server is live-and-dialable, after which the cloud's
sections index (drawer chips source, see state doc §0a) is populated — possibly
followed by inbound GET /library/sections on the server itself.

Usage: python3 connectivity_prober.py <machineIdentifier> <server-token> [--interval 60] [--minutes 1440]
"""
import argparse, socket, ssl, sys, time, urllib.error, urllib.parse, urllib.request, uuid

BASE = "https://servers.plex.tv"

def headers(cid):
    return {
        "X-Plex-Client-Identifier": cid,
        "X-Plex-Version": "1.43.4.10903-e5521bd8c",
        "X-Plex-Provides": "server",
        "X-Plex-Platform": "Linux",
        "X-Plex-Product": "Plex Media Server",
        "X-Plex-Platform-Version": "6.12.69-linuxkit",
        "X-Plex-Device-Name": "jellyplex",
        "X-Plex-Device": "Docker Container",
        "X-Plex-Model": "aarch64",
        "X-Plex-Device-Vendor": "Docker",
        "User-Agent": "PlexMediaServer/1.43.4.10903-e5521bd8c",
    }

def probe(cid, token):
    aid = str(uuid.uuid4())
    url = (f"{BASE}/api/servers/{cid}/connectivity?X-Plex-Token={token}"
           f"&asyncIdentifier={aid}")
    req = urllib.request.Request(url, method="PUT", headers=headers(cid))
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=15) as r:
        body = r.read(300).decode(errors="replace")
    return aid, r.status, round((time.time() - t0) * 1000), body

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cid"); ap.add_argument("token")
    ap.add_argument("--interval", type=int, default=60)
    ap.add_argument("--minutes", type=int, default=1440)
    a = ap.parse_args()
    ctx = ssl._create_unverified_context()
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx)))
    t_end = time.time() + a.minutes * 60
    n = 0
    while time.time() < t_end:
        n += 1
        try:
            aid, st, ms, body = probe(a.cid, a.token)
            print(f"[{time.strftime('%H:%M:%S')}] #{n} PUT connectivity {st} ({ms}ms) aid={aid[:8]} body={body[:120]!r}", flush=True)
        except urllib.error.HTTPError as e:
            print(f"[{time.strftime('%H:%M:%S')}] #{n} HTTPError {e.code} {e.read()[:150]!r}", flush=True)
        except Exception as e:
            print(f"[{time.strftime('%H:%M:%S')}] #{n} {type(e).__name__}: {e}", flush=True)
        time.sleep(a.interval)
