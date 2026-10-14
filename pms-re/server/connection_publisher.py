#!/usr/bin/env python3
"""connection_publisher.py — keep the cloud's view of this server pointing at the
LAN interface. Real PMS republishes connections on its heartbeat; we must too, or
clients get stale/unreachable candidates.

LESSON (2026-10-14, Android "Offline" bug): never publish a loopback URI.
Plex mobile's NATIVE resolver dials the first local=True candidate — on a phone that
means its own 127.0.0.1, which fails hard and marks the server offline. The web
player iterates all candidates, so loopback looks harmless but poisons mobile.
Publish ONLY the LAN address (raw http form — plex.tv parses the IP, classifies
local=True, and synthesizes the https plex.direct URIs itself).

Usage: python3 connection_publisher.py <machineIdentifier> <server-token> [lan_ip] [--minutes N]
"""
import argparse, socket, ssl, sys, time, urllib.parse, urllib.request

def lan_ip():
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "192.168.69.21"

def publish(cid, token, ip):
    q = urllib.parse.urlencode({
        "X-Plex-Token": token,
        "Connection[][uri]": f"http://{ip}:32400",
        "httpsEnabled": "1", "httpsRequired": "0", "dnsRebindingProtection": "0"})
    req = urllib.request.Request(
        f"https://servers.plex.tv/devices/{cid}?{q}", method="PUT",
        headers={"User-Agent": "jellyplex/1.0", "X-Plex-Product": "Plex Media Server",
                 "X-Plex-Client-Identifier": cid})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.status

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cid"); ap.add_argument("token")
    ap.add_argument("ip", nargs="?", default=None)
    ap.add_argument("--minutes", type=int, default=1440)
    ap.add_argument("--interval", type=int, default=300)
    a = ap.parse_args()
    ip = a.ip or lan_ip()
    if ip.startswith("127."):
        sys.exit("refusing to publish loopback — see header comment")
    t_end = time.time() + a.minutes * 60
    n = 0
    while time.time() < t_end:
        try:
            s = publish(a.cid, a.token, ip)
            n += 1
            print(f"[publish] #{n} {ip} -> {s}", flush=True)
        except Exception as e:
            print(f"[publish] FAIL: {type(e).__name__}: {e}", flush=True)
        time.sleep(a.interval)
