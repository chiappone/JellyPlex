#!/usr/bin/env python3
"""PubSub presence client — replays PMS's /sub/eventsource/ SSE subscribe for an arbitrary identity.
Keeps one stream open per identity (auto-reconnects; >25 s ping silence == dead session).
Usage: python3 pubsub_client.py <accountID> <clientIdentifier> <token> [deviceName] [--minutes N]
"""
import socket, ssl, sys, os, time

def build_request(acct, cid, token, device="jellyplex-test", host="pubsub.plex.tv"):
    lines = [
        f"GET /sub/eventsource/{acct}/{cid}?X-Plex-Token={token} HTTP/1.1",
        f"Host: {host}",
        "User-Agent: PlexMediaServer-EventSourceClient/1.43.4.10903-e5521bd8c",
        "Accept: */*",
        f"X-Plex-Client-Identifier: {cid}",
        "X-Plex-Version: 1.43.4.10903-e5521bd8c",
        "X-Plex-Provides: server",
        "X-Plex-Platform: Linux",
        "X-Plex-Product: Plex Media Server",
        "X-Plex-Platform-Version: 6.12.69-linuxkit",
        f"X-Plex-Device-Name: {device}",
        "X-Plex-Device: Docker Container",
        "X-Plex-Model: aarch64",
        "X-Plex-Device-Vendor: Docker",
    ]
    return ("\r\n".join(lines) + "\r\n\r\n").encode()

def ts():
    return time.strftime("%H:%M:%S")

def main():
    acct, cid, token = sys.argv[1], sys.argv[2], sys.argv[3]
    device = sys.argv[4] if len(sys.argv) > 4 and not sys.argv[4].startswith("--") else "jellyplex-test"
    minutes = 5
    if "--minutes" in sys.argv: minutes = int(sys.argv[sys.argv.index("--minutes")+1])
    host = "pubsub.plex.tv"
    if "--host" in sys.argv: host = sys.argv[sys.argv.index("--host")+1]

    req = build_request(acct, cid, token, device, host)
    print(f"[i] request bytes = {len(req)}", flush=True)

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    t_end = time.time() + minutes*60
    s = None
    fail = 0
    while time.time() < t_end:
        try:
            ip = socket.gethostbyname(host)
            s = ctx.wrap_socket(socket.socket(), server_hostname=host)
            s.settimeout(25)  # server pings every 10 s: >25 s silence == dead session
            s.connect((ip, 443))
            print(f"[{ts()}] connected {ip} {s.version()} {s.cipher()[0]} host={host}", flush=True)
            s.sendall(req)
            fail = 0
            while time.time() < t_end:
                chunk = s.recv(4096)
                if not chunk:
                    raise ConnectionError("server closed")
                if chunk.startswith(b"HTTP/"):
                    head = chunk.split(b"\r\n", 1)[0].decode(errors="replace")
                    print(f"[{ts()}] reply: {head}", flush=True)
                for ln in chunk.splitlines():
                    if ln.startswith(b"data:"):
                        txt = ln.decode(errors="replace")
                        print(f"[{ts()}] EVENT: {txt[:400]}", flush=True)
                        # PMS RelayController behavior: respond to startRelay pushes (§0b r5 spec)
                        if 'command="startRelay"' in txt and os.environ.get("JELLYPLEX_SERVER_TOKEN"):
                            import re as _re
                            mh = _re.search(r'host="([^"]+)"', txt); mp = _re.search(r'port="(\d+)"', txt)
                            if mh:
                                try:
                                    import tunnel_client
                                    tunnel_client.ensure_relay(mh.group(1), mp.group(1) if mp else "443")
                                    print(f"[{ts()}] RELAY: startRelay -> tunnel ensure({mh.group(1)})", flush=True)
                                except Exception as _e:
                                    print(f"[{ts()}] RELAY: tunnel spawn FAILED {_e}", flush=True)
                    elif b"\r\n" in ln or ln.strip():
                        s0 = ln.decode(errors="replace")[:200]
                        if s0.strip() and not s0.startswith(": "):
                            print(f"[{ts()}] RAW: {s0}", flush=True)
            s.close()
        except Exception as e:
            fail += 1
            print(f"[{ts()}] session dead ({type(e).__name__}: {e}) fail#{fail}, reconnecting in 3s", flush=True)
            try:
                if s: s.close()
            except Exception:
                pass
            time.sleep(3)

if __name__ == "__main__":
    main()
