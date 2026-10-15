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

LESSON 2 (2026-10-14, §0a round 4): the PUBLISH HEADERS matter. Real PMS PUTs
/devices with the full PlexMediaServer header set (see state doc §3). Our
publisher was sending `User-Agent: jellyplex/1.0` + 2 headers — a different
fingerprint. plex.tv may key its sections-indexer/token-injection on that.
We now replay the byte-exact capture (events.jsonl PUT /devices/<T-cid>):
  user-agent: PlexMediaServer/1.43.4.10903-e5521bd8c
  accept: */* + accept-encoding: gzip + full X-Plex-*(version/provides/platform/
  platform-version/device-name/device/model/vendor) + content-length: 0

Usage: python3 connection_publisher.py <machineIdentifier> <server-token> [lan_ip] \
           [--minutes N] [--port 32400] [--device-name NAME]
"""
import argparse, socket, ssl, sys, time, urllib.parse, urllib.request

def lan_ip():
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "192.168.69.21"

PMS_HEADERS = {  # byte-exact from capture; keep key ORDER and casing identical
    "User-Agent": "PlexMediaServer/1.43.4.10903-e5521bd8c",
    "Accept": "*/*",
    "Accept-Encoding": "gzip",
    "X-Plex-Version": "1.43.4.10903-e5521bd8c",
    "X-Plex-Provides": "server",
    "X-Plex-Platform": "Linux",
    "X-Plex-Product": "Plex Media Server",
    "X-Plex-Platform-Version": "6.12.69-linuxkit",
    "X-Plex-Device": "Docker Container",
    "X-Plex-Model": "aarch64",
    "X-Plex-Device-Vendor": "Docker",
}

def publish(cid, token, ip, port=32400, name="jellyplex", public=None, cert_uuid=None):
    pairs = [("X-Plex-Token", token),
             ("Connection[][uri]", f"http://{ip}:{port}")]
    if public:
        # §0b: plex.tv DROPS raw http://<public-ip> URIs from the devices PUT —
        # public candidates must be published pre-formatted as the synthesized
        # https plex.direct URI (raw-http form is LAN-only). Accepts either
        # "1.2.3.4:32400" (wrapped using cert_uuid) or a full plex.direct https URI.
        if "://" in public:
            uri = public
        else:
            if not cert_uuid:
                sys.exit("--public ip:port form requires --cert-uuid")
            host, _, pport = public.partition(":")
            uri = f"https://{host.replace('.', '-')}.{cert_uuid}.plex.direct:{pport or '32400'}"
        pairs.append(("Connection[][uri]", uri))
    pairs += [("httpsEnabled", "1"), ("httpsRequired", "0"),
              ("dnsRebindingProtection", "0"), ("natLoopbackSupported", "0")]
    q = urllib.parse.urlencode(pairs)
    h = dict(PMS_HEADERS)
    h["X-Plex-Client-Identifier"] = cid
    h["X-Plex-Device-Name"] = name
    req = urllib.request.Request(
        f"https://servers.plex.tv/devices/{cid}?{q}", method="PUT",
        headers=h, data=b"")   # empty body -> Content-Length: 0, like real PMS
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.status

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cid"); ap.add_argument("token")
    ap.add_argument("ip", nargs="?", default=None)
    ap.add_argument("--minutes", type=int, default=1440)
    ap.add_argument("--interval", type=int, default=300)
    ap.add_argument("--port", type=int, default=32400)
    ap.add_argument("--device-name", default="jellyplex")
    ap.add_argument("--force", action="store_true",
                    help="allow publishing loopback URIs (round-6 §0a experiment: byte-exact container reproduction)")
    ap.add_argument("--public", default=None, metavar="IP[:PORT]|URI",
                    help="also publish a direct-WAN connection (bare ip:port needs --cert-uuid, or pass full https plex.direct URI) — §0b round-8 direct-lane")
    ap.add_argument("--cert-uuid", default=None,
                    help="certificate UUID of this server (used to wrap a bare --public ip:port)")
    a = ap.parse_args()
    ip = a.ip or lan_ip()
    if ip.startswith("127.") and not a.force:
        sys.exit("refusing to publish loopback — see header comment (use --force to override)")
    t_end = time.time() + a.minutes * 60
    n = 0
    while time.time() < t_end:
        try:
            s = publish(a.cid, a.token, ip, a.port, a.device_name, public=a.public, cert_uuid=a.cert_uuid)
            n += 1
            print(f"[publish] #{n} {ip}:{a.port} -> {s}", flush=True)
        except Exception as e:
            print(f"[publish] FAIL: {type(e).__name__}: {e}", flush=True)
        time.sleep(a.interval)
