#!/usr/bin/env python3
"""End-to-end check of the JellyPlex library vertical slice against a running server.
Verifies, for BOTH identities (T SNI and scriptedD SNI), the exact JSON shapes the
official Plex client consumes, plus the notifications WebSocket behavior.

Usage: python3 e2e_check.py [--token T]   (default token = any non-empty; server only
checks token presence). Presence in the Plex cloud is verified separately by
polling /api/v2/resources — out of scope here (network pacing).
"""
import json, os, socket, ssl, struct, sys, time, base64, hashlib

HOSTS = {
    "T": "127-0-0-1.414893fa35d543558a727c39ffd1cbb5.plex.direct",
    "D": "127-0-0-1.afdba8bf1a5d43ea9e44e08b62195b16.plex.direct",
}
PORT = int(os.environ.get("JELLYPLEX_TEST_PORT", "32400"))   # A/B runs put the fake on :32401
TOKEN = os.environ.get("JELLYPLEX_TEST_TOKEN", "e2e-token")
FAILURES = []

def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)

def https_get(host, path):
    s = socket.create_connection((host, PORT), 8)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    ss = ctx.wrap_socket(s, server_hostname=host)
    ss.sendall((f"GET {path}{'&' if '?' in path else '?'}X-Plex-Token={TOKEN} HTTP/1.1\r\n"
                f"Host: {host}:{PORT}\r\nAccept: application/json\r\nConnection: close\r\n\r\n").encode())
    buf = b""
    ss.settimeout(8)
    try:
        while True:
            c = ss.recv(65536)
            if not c: break
            buf += c
    except socket.timeout:
        pass
    ss.close()
    head, _, body = buf.partition(b"\r\n\r\n")
    return head, body

def test_identity(tag):
    host = HOSTS[tag]
    print(f"=== identity {tag}: {host[:40]}... ===")
    # 1) library sections — two default placeholder libraries
    _, b = https_get(host, "/library/sections")
    mc = json.loads(b)["MediaContainer"]
    check(f"[{tag}] /library/sections size=2", mc["size"] == 2)
    secs = {x["key"]: (x["title"], x["type"]) for x in mc["Directory"]}
    check(f"[{tag}] section 1 = JellyMovies/movie", secs.get("1") == ("JellyMovies", "movie"), str(secs))
    check(f"[{tag}] section 2 = JellyTV/show", secs.get("2") == ("JellyTV", "show"), str(secs))
    # 2) items in each section
    _, b = https_get(host, "/library/sections/1/all")
    mc = json.loads(b)["MediaContainer"]
    m = mc["Metadata"][0]
    check(f"[{tag}] JellyMovies 1 item 'June Launch Filming Behind the Scenes Take 2'", mc["size"] == 1 and m["title"] == "June Launch Filming Behind the Scenes Take 2")
    check(f"[{tag}] movie has Media/Part/Streams", len(m["Media"][0]["Part"][0]["Stream"]) == 2)
    _, b = https_get(host, "/library/sections/2/all")
    mc = json.loads(b)["MediaContainer"]
    s = mc["Metadata"][0]
    check(f"[{tag}] JellyTV 1 show 'Fake Show'", mc["size"] == 1 and s["title"] == "Fake Show")
    # 3) metadata matches + TV hierarchy
    _, b = https_get(host, f"/library/metadata/{m['ratingKey']}")
    d = json.loads(b)["MediaContainer"]["Metadata"][0]
    check(f"[{tag}] metadata/1 matches item", d["title"] == m["title"] and d["key"] == m["key"])
    check(f"[{tag}] detail has librarySectionID", d.get("librarySectionID") == 1)
    _, b = https_get(host, "/library/metadata/2")
    d = json.loads(b)["MediaContainer"]["Metadata"][0]
    check(f"[{tag}] metadata/2 show w/ 1 Season child", d["type"] == "show" and len(d.get("Season", [])) == 1)
    _, b = https_get(host, "/library/metadata/2/children")
    d = json.loads(b)["MediaContainer"]
    check(f"[{tag}] children = Pilot episode",
          d["size"] == 1 and d["Metadata"][0]["title"] == "Pilot" and d["Metadata"][0]["type"] == "episode")
    _, b = https_get(host, "/library/metadata/3")
    d = json.loads(b)["MediaContainer"]["Metadata"][0]
    check(f"[{tag}] episode has Media/Part/Streams", len(d["Media"][0]["Part"][0]["Stream"]) == 2)
    # 4) hubs — home renders; movies AND tv hubs carry cards
    _, b = https_get(host, "/hubs?count=12&includeLibraryPlaylists=1&includeStations=1&includeRecentChannels=1&includeMeta=1&includeExternalMetadata=1&excludeFields=summary")
    mc = json.loads(b)["MediaContainer"]
    populated = {h["hubIdentifier"]: [m["title"] for m in h.get("Metadata", [])]
                 for h in mc["Hub"] if h.get("Metadata")}
    check(f"[{tag}] movies hub carries June Launch Filming Behind the Scenes Take 2", populated.get("home.movies.recent") == ["June Launch Filming Behind the Scenes Take 2"], str(populated))
    check(f"[{tag}] tv hub carries Fake Show", populated.get("home.television.recent") == ["Fake Show"], str(populated))
    # 5) empty-but-valid sessions
    _, b = https_get(host, "/status/sessions")
    mc = json.loads(b)["MediaContainer"]
    check(f"[{tag}] /status/sessions size=0", mc["size"] == 0)
    # 5b) artwork is a PNG
    _, b = https_get(host, "/library/metadata/1/thumb/1")
    check(f"[{tag}] thumb is PNG", b[:4] == b"\x89PNG")
    # 5b2) /media/providers must carry library section DIRECTORIES in BOTH forms.
    # The Plex app builds its drawer chips from providers.features[type=content].directories
    # (cached in plex.ini). A stub/empty Directory list renders NO chips, silently. §0a r7d.
    _, b = https_get(host, "/media/providers")
    prov = json.loads(b)["MediaContainer"]["MediaProvider"][0]
    dirs = {}
    for f in prov["Feature"]:
        if f.get("type") == "content":
            dirs = {d.get("title"): d for d in f.get("Directory", [])}
    check(f"[{tag}] providers JSON dirs = Home+JellyMovies+JellyTV",
          set(dirs) >= {"Home", "JellyMovies", "JellyTV"}, str(set(dirs)))
    jm = dirs.get("JellyMovies", {})
    check(f"[{tag}] JellyMovies dir has key/hubKey/type/agent/scanner/2 pivots",
          jm.get("key") == "/library/sections/1" and jm.get("hubKey") == "/hubs/sections/1"
          and jm.get("type") == "movie" and jm.get("agent") and jm.get("scanner")
          and len(jm.get("Pivot", [])) == 2, str(jm)[:200])
    s = socket.create_connection((HOSTS[tag], PORT), 8)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    ss = ctx.wrap_socket(s, server_hostname=HOSTS[tag])
    ss.sendall(f"GET /media/providers?X-Plex-Token={TOKEN} HTTP/1.1\r\nHost: x\r\nAccept: application/xml\r\nConnection: close\r\n\r\n".encode())
    buf = b""
    while True:
        c = ss.recv(65536)
        if not c: break
        buf += c
    ss.close()
    xbody = buf.partition(b"\r\n\r\n")[2].decode("utf-8", "replace")
    check(f"[{tag}] providers XML content Feature lists both sections + pivots",
          'key="/library/sections" type="content"' in xbody
          and 'title="JellyMovies"' in xbody and 'title="JellyTV"' in xbody
          and "<Pivot" in xbody and "ProbeMovies" not in xbody)
    # 5c) unauthenticated root gets the real 401 shape
    h, b = https_get(host, "/library/sections")  # helper always sends token; do raw without:
    s = socket.create_connection((HOSTS[tag], PORT), 8)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    ss = ctx.wrap_socket(s, server_hostname=HOSTS[tag])
    ss.sendall(f"GET /library/sections HTTP/1.1\r\nHost: x\r\nAccept: application/json\r\nConnection: close\r\n\r\n".encode())
    raw = ss.recv(65536); ss.close()
    check(f"[{tag}] 401 without token", raw.startswith(b"HTTP/1.1 401"))

def test_websocket(tag):
    host = HOSTS[tag]
    print(f"=== websocket notifications ({tag}) ===")
    s = socket.create_connection((host, PORT), 8)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    ss = ctx.wrap_socket(s, server_hostname=host)
    key = base64.b64encode(os.urandom(16)).decode()
    ss.sendall(f"GET /:/websockets/notifications?X-Plex-Token={TOKEN} HTTP/1.1\r\n"
               f"Host: {host}:{PORT}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
    time.sleep(0.5)
    data = ss.recv(4096)
    check(f"[{tag}] WS 101 handshake", data.startswith(b"HTTP/1.1 101"))
    expect = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
    check(f"[{tag}] WS accept key correct", expect.encode() in data)
    ss.settimeout(15)
    try:
        f = ss.recv(64)
        check(f"[{tag}] WS ping frame 89013f within 15s", f[:3] == b"\x89\x01\x3f", f.hex())
    except socket.timeout:
        check(f"[{tag}] WS ping frame 89013f within 15s", False, "timeout")
    ss.close()

def test_xml_fallback():
    print("=== XML content negotiation (legacy clients) ===")
    host = HOSTS["T"]
    s = socket.create_connection((host, PORT), 8)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    ss = ctx.wrap_socket(s, server_hostname=host)
    ss.sendall(f"GET /library/sections?X-Plex-Token={TOKEN} HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n".encode())
    buf = b""
    ss.settimeout(8)
    try:
        while True:
            c = ss.recv(65536)
            if not c: break
            buf += c
    except socket.timeout: pass
    ss.close()
    body = buf.partition(b"\r\n\r\n")[2]
    check("T /library/sections XML when no Accept", b"<MediaContainer" in body and b'Directory' in body)

if __name__ == "__main__":
    for t in ("T", "D"):
        test_identity(t)
        test_websocket(t)
    test_xml_fallback()
    print()
    if FAILURES:
        print(f"RESULT: {len(FAILURES)} FAILURES: {FAILURES}")
        sys.exit(1)
    print("RESULT: ALL CHECKS PASS")
