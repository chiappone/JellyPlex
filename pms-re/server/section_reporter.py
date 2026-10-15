#!/usr/bin/env python3
"""servers.xml section reporter — the missing cloud step for library visibility.

Real PMS publishes its libraries to plex.tv inside the legacy heartbeat:
  POST https://servers.plex.tv/servers.xml?auth_token=<server-token>
  Content-Type: application/xml + full X-Plex server header set
  body: <MediaContainer size="1+<sections>">
          <Server relay="0" name="<deviceName>" host="" localAddresses="<ip>"
                  machineIdentifier="<cid>" version="<ver>" date="<usec>"/>
          <Directory key="1" type="movie" title="..." agent="..." scanner="..."
                     language="en-US" metadataAgentProviderGroupId="1" uuid="..."
                     updatedAt="..." createdAt="..." content="1" directory="1"
                     contentChangedAt="-1" hidden="0">
            <Location id="1" pathHash="<sha256(path)>"/>
          </Directory>
        </MediaContainer>
Captured byte-exact from pms-re container 2026-10-14.
STATUS (state doc §0a): TESTED as the chips trigger — IT IS NOT. The fake
reporting sections here still produced no chips, and real PMS 422s the same
POST while keeping its chips. Keep for cloud fidelity/telemetry only; do not
expect drawer chips from this path.

Usage: python3 section_reporter.py <deviceName> <machineIdentifier> <token> \
           --section 'type=movie|title=Fake Movies|uuid=<uuid>|location=/fake' [--minutes N]
Simpler mode: sections are read from ../json_bodies/library_sections.json (the same
Directory objects jellyplex_server.py serves), so fake and cloud never diverge.
"""
import argparse, hashlib, json, os, re, socket, ssl, sys, time
import urllib.parse

SERVER_VERSION = os.environ.get("JELLYPLEX_VERSION", "1.43.4.10903-e5521bd8c")
HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL = "127.0.0.1"  # auth via query token, like PMS; host is servers.plex.tv

def lan_ip():
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "192.168.69.21"

def build_body(name, cid, sections):
    now = int(time.time())
    parts = [f'<MediaContainer size="{1+len(sections)}">\n',
             f'<Server relay="0" name="{name}" host="" localAddresses="{lan_ip()}" '
             f'machineIdentifier="{cid}" version="{SERVER_VERSION}" date="{now}000000" />']
    for i, s in enumerate(sections, 1):
        loc = (s.get("Location") or [{}])[0].get("path", "/fake")
        parts.append(
            f'<Directory key="{s.get("key", i)}" type="{s.get("type", "movie")}" '
            f'title="{xml_escape(s.get("title", "Library"))}" agent="{s.get("agent", "com.plexapp.agents.none")}" '
            f'scanner="{xml_escape(s.get("scanner", "Plex Video Files"))}" language="{s.get("language", "en-US")}" '
            f'metadataAgentProviderGroupId="1" uuid="{s.get("uuid", "00000000-0000-0000-0000-000000000000")}" '
            f'updatedAt="{s.get("updatedAt", now)}" createdAt="{s.get("createdAt", now)}" content="1" '
            f'directory="1" contentChangedAt="{s.get("contentChangedAt", -1)}" hidden="0">\n'
            f'  <Location id="{(s.get("Location") or [{}])[0].get("id", 1)}" '
            f'pathHash="{hashlib.sha256(loc.encode()).hexdigest()}" />\n'
            f'</Directory>')
    parts.append("\n</MediaContainer>\n")
    return "".join(parts).encode()

def xml_escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")

def post(name, cid, token, body):
    req = (f"POST /servers.xml?auth_token={urllib.parse.quote(token)} HTTP/1.1\r\n"
           f"Host: servers.plex.tv\r\n"
           f"User-Agent: PlexMediaServer/{SERVER_VERSION}\r\n"
           f"Accept: */*\r\n"
           f"X-Plex-Client-Identifier: {cid}\r\n"
           f"X-Plex-Version: {SERVER_VERSION}\r\n"
           f"X-Plex-Provides: server\r\n"
           f"X-Plex-Platform: Linux\r\n"
           f"X-Plex-Product: Plex Media Server\r\n"
           f"X-Plex-Platform-Version: 6.12.69-linuxkit\r\n"
           f"X-Plex-Device-Name: {name}\r\n"
           f"X-Plex-Device: Docker Container\r\n"
           f"X-Plex-Model: aarch64\r\n"
           f"X-Plex-Device-Vendor: Docker\r\n"
           f"Content-Type: application/xml\r\n"
           f"Content-Length: {len(body)}\r\n\r\n").encode() + body
    s = socket.create_connection(("servers.plex.tv", 443), 15)
    ctx = ssl.create_default_context()
    ss = ctx.wrap_socket(s, server_hostname="servers.plex.tv")
    ss.sendall(req)
    resp = ss.recv(65536)
    ss.close()
    m = re.match(rb"HTTP/(\d\.\d) (\d{3}) [^\r\n]*", resp)
    status = int(m.group(2)) if m else -1
    deft = resp.split(b"\r\n\r\n", 1)[1][:200].decode(errors="replace")
    return status, deft

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("cid")
    ap.add_argument("token")
    ap.add_argument("--minutes", type=int, default=720)
    ap.add_argument("--interval", type=int, default=300, help="seconds between reports (PMS is ~4-12 min)")
    ap.add_argument("--sections-file", default=os.path.join(HERE, "json_bodies", "library_sections.json"))
    a = ap.parse_args()
    sections = json.load(open(a.sections_file))["MediaContainer"].get("Directory", [])
    print(f"[reporter] {a.name} cid={a.cid[:12]}... sections={[s.get('title') for s in sections]}", flush=True)
    body = build_body(a.name, a.cid, sections)
    t_end = time.time() + a.minutes * 60
    n = 0
    while time.time() < t_end:
        try:
            status, snippet = post(a.name, a.cid, a.token, body)
        except Exception as e:
            status, snippet = -1, f"{type(e).__name__}: {e}"
        n += 1
        print(f"[reporter] POST #{n} -> {status} {snippet[:120]}", flush=True)
        body = build_body(a.name, a.cid, sections)  # rebuild (dates fresh)
        time.sleep(a.interval)

if __name__ == "__main__":
    main()
