#!/usr/bin/env python3
"""JellyPlex server: PMS-compatible HTTP+TLS on :32400 (dual-detect, SNI dual-cert),
JSON/XML content negotiation, pubsub-backed presence via sibling pubsub_client.py."""
import sys, os, time, threading, socket, ssl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer, HTTPServer
from urllib.parse import urlparse, parse_qs

CID = "7713ec7d54a616a4f10822788f89ed8316319730"
DCID = "4309177f7e777e5818a1945d703aadfb57658597"   # scriptedD clientIdentifier
DUUID = "afdba8bf1a5d43ea9e44e08b62195b16"           # scriptedD cert uuid
VERSION = "1.43.4.10903-e5521bd8c"
UUID = "414893fa35d543558a727c39ffd1cbb5"
START = int(time.time())
try:
    LAN = socket.gethostbyname(socket.gethostname())
except OSError:
    LAN = "192.168.69.21"

LOG = open(os.environ.get("JELLYPLEX_LOG", os.path.join(os.path.dirname(os.path.abspath(__file__)), "jellyplex.log")), "a", buffering=1)

import base64, hashlib
_HERE = os.path.dirname(os.path.abspath(__file__))
JB = {}
for _n in ("media_providers", "root", "library_sections", "identity",
           "section_all", "section_all_tv", "metadata", "metadata_show", "metadata_episode",
           "season_children", "hubs", "status_sessions"):
    try:
        JB[_n] = open(os.path.join(_HERE, "json_bodies", _n + ".json"), "rb").read()
    except Exception as _e:
        print(f"WARN: json body {_n}: {_e}", flush=True)
JSON_CT = "application/json; charset=utf-8"
WS_GUIDE = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

def X(s): return ('<?xml version="1.0" encoding="UTF-8"?>\n' + s).encode()

def servers_xml(port):
    return X(('<MediaContainer>\n'
              f'<Server name="5ec362814f12" address="127.0.0.1" port="{port}" machineIdentifier="{CID}" '
              f'version="{VERSION}" platform="Linux" platformVersion="6.12.69-linuxkit" product="Plex Media Server"/>\n'
              '</MediaContainer>\n').replace("127.0.0.1", LAN))

def identity_xml():
    return X(f'<MediaContainer size="0" apiVersion="1.2.3" claimed="1" machineIdentifier="{CID}" startState="finished" version="{VERSION}"></MediaContainer>')

MC = ('<MediaContainer size="{size}" allowCameraUpload="1" allowChannelAccess="1" allowMediaDeletion="1" '
      'allowSharing="1" allowSync="1" allowTuners="1" apiVersion="1.2.3" backgroundProcessing="1" '
      'certificate="1" companionProxy="1" countryCode="usa" diagnostics="logs" eventStream="1" '
      'friendlyName="5ec362814f12" hubSearch="1" itemClusters="1" machineIdentifier="{cid}" '
      'mediaProviders="1" multiuser="1" myPlex="1" myPlexMappingState="mapped" myPlexSigninState="ok" '
      'myPlexSubscription="1" myPlexUsername="owner@example.com" ownerFeatures="1de7284e-8b37-4c7c-8913-84070d6bf101" '
      'platform="Linux" platformVersion="6.12.69-linuxkit" privateNetwork="1" pushTransactions="1" '
      'startTime="{st}" sync="0" transcoderActiveVideoSessions="0" transcoderAudio="1" transcoderXml="1" '
      'unknownPublishErrors="0" upgradeToHTTPSIfSupported="1" username="chiappone" version="{ver}" walrus="1">{body}</MediaContainer>')

def mc(size=0, body=""):
    return X(MC.format(size=size, cid=CID, st=START, ver=VERSION, body=body))

MOVIE = ('<Video key="/library/metadata/1" title="Fake Movie" type="movie" librarySectionID="1" '
         'ratingKey="1" summary="A synthetic movie served by a non-Plex process." year="2026" rating="8.8" '
         'genre="Sci-Fi" contentRating="PG-13" studio="Fake Studios" duration="600000" originallyAvailableAt="2026-01-01" '
         'addedAt="{now}" updatedAt="{now}" leaf="1">'
         '<Media videoBitrate="5000" audioBitrate="192" audioChannels="2" audioCodec="aac" container="mp4" '
         'duration="600000" height="1080" width="1920">'
         '<Part accessible="1" exists="1" key="/library/parts/1/file.mp4" duration="600000" file="/fake/movie.mp4" size="100000000">'
         '<Stream codec="h264" bitrate="5000" width="1920" height="1080" frameRate="24" selected="1" default="1" index="0" streamType="1"/>'
         '<Stream codec="aac" bitrate="192" channels="2" selected="1" default="1" index="1" streamType="2" language="English"/>'
         '</Part></Media></Video>')

ROOT = """<MediaContainer size="0" allowCameraUpload="1" allowChannelAccess="1" allowMediaDeletion="1" allowSharing="1" allowSync="1" allowTuners="1" apiVersion="1.2.3" backgroundProcessing="1" certificate="1" companionProxy="1" countryCode="usa" diagnostics="logs,databases" eventStream="1" friendlyName="5ec362814f12" generatorClientIdentifier="7713ec7d54a616a4f10822788f89ed8316319730" generatorHost="http://127.0.0.1:32400" generatorPort="32400" generatorVersion="1.43.4.10903-e5521bd8c" hubFeatures="42928195930" hubSearch="1" itemClusters="1" livetv="7" machineIdentifier="7713ec7d54a616a4f10822788f89ed8316319730" mediaProviders="1" multiuser="1" myPlex="1" myPlexMappingState="mapped" myPlexSigninState="ok" myPlexSubscription="1" myPlexUsername="owner@example.com" offlineTranscode="1" ownerFeatures="1de7284e-8b37-4c7c-8913-84070d6bf101" ownerID="3501679" photoAutoTag="1" platform="Linux" platformVersion="6.12.69-linuxkit" pluginStates="1" pushTransactions="1" restart="0" startTime="1791929000" streamContainingPhotos="1" sync="0" temporary="0" transcoderAudio="1" transcoderVideo="1" transcoderVideoBitrates="60,2000,3000,4000,5000,6000,8000,10000" transcoderVideoResolutions="128,192,320,512,640,720,1080" tvdb1="1" tvdb2="1" tvra="1" unknownPublishErrors="0" upgradeToHTTPSIfSupported="1" username="owner@example.com" version="1.43.4.10903-e5521bd8c" viewContainerClasses="40" walrus="1">
<Directory count="1" key="/library/sections" title="Library"/>
</MediaContainer>"""

ROOT_PROVIDERS = """<MediaContainer size="1" allowsSync="1" canManage="1">
<MediaProvider key="providers.all" type="all" title="All" canManage="1" allowsSync="1" order="0" prompt="false"/>
</MediaContainer>"""

SECTIONS = ('<Directory size="1" filters="1" refreshing="0" key="/library/sections/1/all" title="Fake Movies" '
            'updatedAt="{now}" createdAt="{now}" scanner="Plex Video Files" agent="com.plexapp.agents.none" '
            'location="/fake" health="good" type="movie" id="1"/>')

HUBS = ('<Hub key="/library/sections/1/all" title="Fake Movies" type="movie" context="library.section" size="1">'
        '<Video key="/library/metadata/1" title="Fake Movie" type="movie" ratingKey="1" year="2026" '
        'duration="600000" addedAt="{now}" leaf="1"/></Hub>')

PNG1x1 = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x0c\xcaK\x00\x00\x00\x00IEND\xaeB`\x82"

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, fmt, *a): pass
    def handle_one(self):
        u = self.path
        q = parse_qs(urlparse(u).query)
        tok = (q.get("X-Plex-Token", ["(none)"])[0] or "(none)")[:12]
        LOG.write(f"{time.strftime('%H:%M:%S')} [{self.server.tag}]{'[TLS sni=' + (getattr(self.connection, '_srv_sni', '') or '?') + ']' if isinstance(self.connection, ssl.SSLSocket) else '[plain]'} {self.command} {u[:400]} tok={tok} ua={self.headers.get('User-Agent','?')[:40]}\n")
        p = urlparse(u).path
        now = str(int(time.time()))
        hdr_tok = self.headers.get("X-Plex-Token")
        token = (q.get("X-Plex-Token", [""])[0] or hdr_tok or "").strip()
        want_json = "json" in (self.headers.get("Accept") or "").lower()
        if p == "/identity":
            if want_json and "identity" in JB:
                return self.reply(200, JB["identity"], JSON_CT)
            return self.reply(200, identity_xml())
        if p == "/servers":
            return self.reply(200, servers_xml(self.server.http_port))
        if p == "/:/websockets/notifications":
            if (self.headers.get("Upgrade") or "").lower() == "websocket":
                return self.websocket_notifications()
            return self.reply(200, mc(0))
        if p in ("/", "/:/prefs", "/myplex/account", "/library/sections", "/media/providers") and not token:
            return self.reply(401)
        if p == "/media/providers":
            if want_json and "media_providers" in JB:
                return self.reply(200, JB["media_providers"], JSON_CT)
            return self.reply(200, X(ROOT_PROVIDERS))
        if p == "/":
            if want_json and "root" in JB:
                return self.reply(200, JB["root"], JSON_CT)
            return self.reply(200, X(ROOT))
        if p in ("/:/prefs", "/myplex/account"):
            return self.reply(200, mc(0))
        if p == "/status/sessions":
            if want_json and "status_sessions" in JB:
                return self.reply(200, JB["status_sessions"], JSON_CT)
            return self.reply(200, mc(0))
        if p == "/photo/:/transcode":
            return self.reply(200, PNG1x1, "image/png")
        if p == "/library/sections":
            if want_json and "library_sections" in JB:
                return self.reply(200, JB["library_sections"], JSON_CT)
            return self.reply(200, mc(1, SECTIONS.format(now=now)))
        if p.startswith("/library/sections/") and p.endswith("/all"):
            if want_json:
                n = p.split("/")[3] if len(p.split("/")) > 3 else "1"
                key = "section_all_tv" if n == "2" else "section_all"
                if key in JB:
                    return self.reply(200, JB[key], JSON_CT)
            return self.reply(200, mc(1, MOVIE.format(now=now)))
        if p.startswith("/hubs/home/recentlyAdded") or p.startswith("/hubs/recentlyAdded"):
            if want_json:
                key = "section_all_tv" if q.get("type", [""])[0] == "2" else "section_all"
                if key in JB:
                    return self.reply(200, JB[key], JSON_CT)
            return self.reply(200, mc(1, HUBS.format(now=now)))
        if p.startswith("/hubs/sections/home") or p.startswith("/hubs/webhome") or p.startswith("/hubs"):
            if want_json and "hubs" in JB:
                return self.reply(200, JB["hubs"], JSON_CT)
            return self.reply(200, mc(1, HUBS.format(now=now)))
        if p.startswith("/library/metadata/"):
            if any(seg in p for seg in ("/thumb", "/art", "/squareArt", "/clearLogo", "/banner")):
                return self.reply(200, PNG1x1, "image/png")
            if want_json:
                seg = p.split("/")
                rid = seg[3] if len(seg) > 3 else "1"
                if any(s in p for s in ("/children", "/allLeaves", "/leaves")):
                    if "season_children" in JB:
                        return self.reply(200, JB["season_children"], JSON_CT)
                key = {"1": "metadata", "2": "metadata_show", "3": "metadata_episode"}.get(rid, "metadata")
                if key in JB:
                    return self.reply(200, JB[key], JSON_CT)
            return self.reply(200, mc(1, MOVIE.format(now=now)))
        if p.startswith("/library/parts"):
            return self.reply(404)
        return self.reply(200, mc(0))
    def websocket_notifications(self):
        """Real PMS behavior (captured 2026-10-14 from container): HTTP/1.1 101 + X-Plex-Protocol
        + 1-byte ping frames (0x89 0x01 0x3f) every ~10 s. Hold the socket open."""
        key = self.headers.get("Sec-WebSocket-Key", "")
        accept = base64.b64encode(hashlib.sha1((key + WS_GUIDE).encode()).digest()).decode()
        LOG.write(f"    -> WS 101 upgrade held (key={key[:12]}...)\n")
        try:
            self.wfile.write(("HTTP/1.1 101 Switching Protocols\r\n"
                              "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                              f"Sec-WebSocket-Accept: {accept}\r\n"
                              "X-Plex-Protocol: 1.0\r\nCache-Control: no-cache\r\n\r\n").encode())
            self.wfile.flush()
            self.close_connection = True
            while True:
                time.sleep(10)
                self.wfile.write(b"\x89\x01\x3f")   # server->client ping, payload '?'
                self.wfile.flush()
        except Exception as e:
            LOG.write(f"  ws-close: {type(e).__name__}: {e}\n")
    def reply(self, code, body=b"", ctype="text/xml; charset=utf-8"):
        try:
            LOG.write(f"    -> {self.command if hasattr(self,'command') else '?'} {getattr(self,'path','?')[:80]} RESP {code} len={len(body)}\n")
        except Exception:
            pass
        _host = self.headers.get("Host", "") if hasattr(self, "headers") else ""
        if "afdba8bf" in ((getattr(self.connection, "_srv_sni", "") or "") + _host):
            body = (body.replace(CID.encode(), DCID.encode())
                        .replace(UUID.encode(), DUUID.encode())
                        .replace(b"5ec362814f12", b"scriptedD")
                        .replace(b"17c204a97253", b"scriptedD"))
        if code == 401:
            # byte-for-byte shape of real PMS unauthenticated replies (verified 2026-10-14 from container):
            # GET / -> 193-byte HTML w/ web/index.html redirect script; others -> plain 91-byte HTML
            path = urlparse(getattr(self, "path", "/")).path
            body = (b"<html><head><script>window.location = window.location.href.match(/(^.+\\/)[^\\/]*$/)[1] + 'web/index.html';</script><title>Unauthorized</title></head><body><h1>401 Unauthorized</h1></body></html>"
                    if path == "/" else
                    b"<html><head><title>Unauthorized</title></head><body><h1>401 Unauthorized</h1></body></html>")
            ctype = "text/html"
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin", "*"))
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Access-Control-Allow-Headers", "*")
            self.send_header("Access-Control-Expose-Headers", "X-Plex-Protocol")
            self.send_header("X-Plex-Protocol", "1.0")
            self.end_headers()
            if body: self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError) as e:
            LOG.write(f"  write-fail: {e}\n")
        except Exception as e:
            LOG.write(f"  reply-EXC: {type(e).__name__}: {e}\n")
    def do_GET(self):
        try: self.handle_one()
        except Exception as e:
            import traceback; LOG.write("  handle-EXC: " + traceback.format_exc()[-500:] + "\n")
    def do_POST(self):
        ln = int(self.headers.get("Content-Length") or 0)
        if ln: self.rfile.read(ln)
        self.handle_one()
    do_PUT = do_POST
    do_DELETE = do_GET
    def do_OPTIONS(self):
        try:
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin", "*"))
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "*")
            self.send_header("Access-Control-Max-Age", "86400")
            self.end_headers()
        except Exception: pass

def serve_http(port, tag):
    s = ThreadingHTTPServer(("0.0.0.0", port), H)
    s.tag = tag; s.http_port = 32400
    print(f"HTTP {tag} on :{port}", flush=True)
    s.serve_forever()

def build_ctx():
    """TLS context: default = Identity T bundle; SNI containing 'afdba8bf' (Identity D cert uuid) serves D's Plex-issued cert."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(os.environ.get("PMS_TLS_BUNDLE", "/Users/chris.chiappone/scratch/pms-re/tls_bundle.pem"))
    dctx = None
    try:
        dctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        dctx.load_cert_chain(certfile=os.environ.get("PMS_D_CERT", "/Users/chris.chiappone/scratch/pms-re/d_cert.out"),
                             keyfile=os.environ.get("PMS_D_KEY", "/Users/chris.chiappone/scratch/pms-re/d_key.pem"))
    except Exception as e:
        print(f"WARN: D cert load failed: {e}", flush=True)
    def _sni(sslsock, name, c):
        if dctx is not None and name and "afdba8bf" in name:
            sslsock.context = dctx
        try:
            sslsock._srv_sni = name or ""
        except Exception:
            pass
    ctx.sni_callback = _sni
    return ctx

def serve_tls(port, tag):
    s = ThreadingHTTPServer(("::", port), H)   # dual-stack ("::" + v6only=0 default in python)
    s.tag = tag; s.http_port = 32400
    ctx = build_ctx()
    s.socket = ctx.wrap_socket(s.socket, server_side=True)
    print(f"TLS {tag} on :{port}", flush=True)
    s.serve_forever()

def serve_dual(port, tag):
    """Accept both TLS and plain HTTP on the same port (like real PMS on 32400)."""
    # dummy bound server object to satisfy handler plumbing (we never use its socket)
    shim = ThreadingHTTPServer(("127.0.0.1", 0), H)
    shim.tag = tag; shim.http_port = 32400
    threading.Thread(target=shim.serve_forever, kwargs={"poll_interval": 3600}, daemon=True).start()

    raw = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    raw.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    raw.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)  # accept v4-mapped too: real PMS + docker-proxy served [::]:32400
    raw.bind(("::", port)); raw.listen(64)
    ctx = build_ctx()

    def handle_conn(sock):
        try:
            head = sock.recv(1, socket.MSG_PEEK)
            if head and head[0] == 0x16:  # TLS ClientHello record
                sock = ctx.wrap_socket(sock, server_side=True)
            H(sock, sock.getpeername(), shim)
        except Exception:
            try: sock.close()
            except Exception: pass

    print(f"DUAL {tag} on :{port}", flush=True)
    while True:
        c, _ = raw.accept()
        threading.Thread(target=handle_conn, args=(c,), daemon=True).start()

if __name__ == "__main__":
    threading.Thread(target=serve_dual, args=(32400, "jellyplex"), daemon=True).start()
    time.sleep(1e6)
