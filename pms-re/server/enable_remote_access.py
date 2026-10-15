#!/usr/bin/env python3
"""enable_remote_access.py — scriptedD counterpart of PMS's PublishServerOnPlexOnlineKey flow.

When the app toggles "Enable Remote Access" it PUTs /:/prefs?PublishServerOnPlexOnlineKey=true
to the SERVER; real PMS then runs its mapping-publish cycle to plex.tv, after which the cloud
begins synthesizing relay offer rows for the server (relay=1 connections in resources.xml)
and pushes startRelay over the server's pubsub SSE on first remote client use.
(PMS's own POST servers.xml gets 422 for BOTH real-T and scriptedD — included anyway for
fidelity; the relay offer empirically followed the whole cycle: servers.xml + PUT devices
with natLoopbackSupported + connectivity check.)

Usage: enable_remote_access.py <clientIdentifier> <serverToken> <publishUri> [--sections <uuids json>]
  e.g. enable_remote_access.py 4309177f... mtFF... http://192.168.69.21:32401
"""
import sys, os, json, time, threading, urllib.request, urllib.parse, urllib.error

# fake's own sections (ids/titles/agents/scanners must match /media/providers, uuids from it)
SECTIONS = [
    ("1", "JellyMovies", "movie", "tv.plex.agents.movie", "Plex Movie", "2f6b1e0a-9c4d-4b6e-a3f1-77d2c5e9a410"),
    ("2", "JellyTV", "show", "tv.plex.agents.series", "Plex TV Series", "8c3d5a7e-1b2f-4c9d-b0a6-33e7f4d8b205"),
]

def req(method, url, headers=None, body=None):
    r = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, resp.read()[:400]
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:400]
    except Exception as e:
        return None, str(e).encode()

def main():
    cid, tok, uri = sys.argv[1], sys.argv[2], sys.argv[3]
    # public address:port for the 201-shaped servers.xml (argv[4] or JELLYPLEX_PUBLISH_WAN env)
    wan = sys.argv[4] if len(sys.argv) > 4 else os.environ.get("JELLYPLEX_PUBLISH_WAN", "")
    public_ip, _, public_port = (wan or uri.replace("http://", "")).partition(":")
    public_port = public_port or "32400"
    devname = "scriptedD"
    # PMS-identical header set (UA + X-Plex family), per connection_publisher.py conventions
    H = {
        "User-Agent": "PlexMediaServer/1.43.4.10903-e5521bd8c",
        "X-Plex-Client-Identifier": cid,
        "X-Plex-Version": "1.43.4.10903-e5521bd8c",
        "X-Plex-Provides": "server",
        "X-Plex-Platform": "Linux",
        "X-Plex-Product": "Plex Media Server",
        "X-Plex-Platform-Version": "6.12.69-linuxkit",
        "X-Plex-Device-Name": devname,
        "X-Plex-Device": "Docker Container",
        "X-Plex-Model": "aarch64",
        "X-Plex-Device-Vendor": "Docker",
    }
    # 1. mapping publish — T-shaped 201 body (state doc §0b r9): the winning
    # servers.xml carries relay="1" relayProtocols="ssh" address=<public ip>
    # port=<public port> plus section <Directory> lines. Old shape (relay="0",
    # host="", no address/port) 422s. Requires --address/--port for the public side.
    body_parts = [f'<Server relay="1" relayProtocols="ssh" name="{devname}" host="" '
                  f'address="{public_ip}" localAddresses="{urllib.parse.urlparse(uri).hostname}" port="{public_port}" '
                  f'machineIdentifier="{cid}" '
                  f'version="1.43.4.10903-e5521bd8c" date="{int(time.time()*1e6)}" />']
    for did, dtitle, dtype, dagent, dscan, duuid in SECTIONS:
        body_parts.append(f'<Directory key="{did}" type="{dtype}" title="{dtitle}" agent="{dagent}" scanner="{dscan}" '
                          f'language="en-US" metadataAgentProviderGroupId="1" uuid="{duuid}" '
                          f'updatedAt="{int(time.time())}" createdAt="{int(time.time())}" scannedAt="{int(time.time())}" '
                          f'content="1" directory="1" contentChangedAt="0" hidden="0"/>')
    body = ('<MediaContainer size="%d">\n' % (1+len(SECTIONS)) + "\n".join(body_parts) + "\n</MediaContainer>\n").encode()
    H1 = dict(H, **{"Content-Type": "application/xml"})
    st, rd = req("POST", f"https://servers.plex.tv/servers.xml?auth_token={tok}", H1, body)
    print(f"POST servers.xml -> {st} {rd[:120]!r}")

    # 2. PUT devices with the full PMS param set incl. natLoopbackSupported (this is T's exact shape)
    q = urllib.parse.urlencode([
        ("Connection[][uri]", uri),
        ("httpsEnabled", "1"), ("httpsRequired", "0"),
        ("dnsRebindingProtection", "0"), ("natLoopbackSupported", "0"),
        ("X-Plex-Token", tok)])
    st, rd = req("PUT", f"https://servers.plex.tv/devices/{cid}?{q}", H)
    print(f"PUT devices -> {st} {rd[:160]!r}")

    # 3. connectivity check (async) — reply arrives on the SSE stream as notifyConnectivity
    aid = f"ra-{int(time.time())}"
    q2 = urllib.parse.urlencode({"X-Plex-Token": tok, "asyncIdentifier": aid})
    st, rd = req("PUT", f"https://servers.plex.tv/api/servers/{cid}/connectivity?{q2}", H)
    print(f"PUT connectivity -> {st} (aid={aid}; watch pubsub_client EVENT log)")

if __name__ == "__main__":
    main()
