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
MID = "e37c1652-0cfa-41fa-ace9-19b47a638dd4"         # T machineIdentifier (raw UUID, appears in prefs body)
D_MID = "ae0a6bc9-641b-45e0-9503-30e5b965724b"       # scriptedD machineIdentifier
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
           "season_children", "hubs", "status_sessions",
           "T_section_prefs", "T_library_all", "T_playlists_all", "T_library_changestamp",
           "T_hubs_home_onDeck", "T_hubs_home_continueWatching",
           "prefs", "myplex_account", "accounts1"):
    try:
        JB[_n] = open(os.path.join(_HERE, "json_bodies", _n + ".json"), "rb").read()
    except Exception as _e:
        print(f"WARN: json body {_n}: {_e}", flush=True)
try:
    PREFS_XML = open(os.path.join(_HERE, "json_bodies", "section_prefs.xml"), "rb").read()
    CHSTAMP_XML = open(os.path.join(_HERE, "json_bodies", "section_changestamp.xml"), "rb").read()
except Exception as _e:
    PREFS_XML = CHSTAMP_XML = None; print(f"WARN: xml bodies: {_e}", flush=True)

# Settings-pane documents captured byte-exact from real PMS (pms-re) 2026-10-15, sanitized
# (owner email/name -> placeholders, subscriptionFeatures list stripped). Served for
# /: /prefs, /myplex/account, /accounts/1 + the real PMS 403 on PUT /myplex/refreshReachability.
# The app's server-settings pane calls exactly these four endpoints; stub mc(0) replies made it
# render "There was an Unexpected error".
def _xb(n):
    _p = os.path.join(_HERE, "xml_bodies", n)
    return open(_p, "rb").read() if os.path.exists(_p) else None
PANE_PREFS = _xb("prefs.xml")
PANE_MYPLEX = _xb("myplex_account.xml")
PANE_ACCTS = _xb("accounts1.xml")
FORBID_HTML = b"<html><head><title>Forbidden</title></head><body><h1>403 Forbidden</h1></body></html>"

# --- remote-access (Enable Remote Access toggle) state + cloud cycle (§0b) ---
import re as _re
import subprocess as _sp
RA_FLAG = [os.environ.get("JELLYPLEX_REMOTE_ACCESS", "0") == "1"]
PREFS_OVERRIDE = {}   # id -> value as PUT by the settings pane (ManualPortMappingPort etc.)

def _prefs_doc(want_json):
    """Serve the captured real-PMS prefs document with PublishServerOnPlexOnlineKey live-set."""
    val = "true" if RA_FLAG[0] else "false"
    xval = "1" if RA_FLAG[0] else "0"
    if want_json and "prefs" in JB:
        s = _re.sub(rb'("id":"PublishServerOnPlexOnlineKey".*?"value":)(true|false)',
                    lambda m: m.group(1) + val.encode(), JB["prefs"], count=1, flags=_re.S)
        for k, v in PREFS_OVERRIDE.items():
            if k == "PublishServerOnPlexOnlineKey":
                continue
            jv = "true" if v.lower() in ("true", "1") and len(v) <= 1 else v
            s = _re.sub(('("id":"%s".*?"value":)(?:"[^"]*"|[\\w.]+)' % _re.escape(k)).encode(),
                        lambda m, jv=jv: m.group(1) + (jv.encode() if jv.replace('.','',1).isdigit() or jv in ("true","false") else b'"' + jv.encode() + b'"'),
                        s, count=1, flags=_re.S)
        return s
    if PANE_PREFS:
        s = _re.sub((r'(id="PublishServerOnPlexOnlineKey"[^>]*?value=")[01](")').encode(),
                    lambda m: m.group(1) + xval.encode() + m.group(2), PANE_PREFS, count=1)
        for k, v in PREFS_OVERRIDE.items():
            if k == "PublishServerOnPlexOnlineKey":
                continue
            s = _re.sub((r'(id="%s"[^>]*?value=")[^"]*(")' % _re.escape(k)).encode(),
                        lambda m, v=v: m.group(1) + v.encode() + m.group(2), s, count=1)
        return s
    return mc(0)

def _ra_step(mode):
    """Fire PMS's mapping-publish cycle against plex.tv (relay-offer trigger). Needs env
    JELLYPLEX_SERVER_TOKEN (+ optional JELLYPLEX_PUBLISH_URI). Failures are logged, not fatal."""
    tok = os.environ.get("JELLYPLEX_SERVER_TOKEN", "")
    if not tok:
        LOG.write("    RA cycle SKIPPED: JELLYPLEX_SERVER_TOKEN not set\n")
        return
    cid = DCID if os.environ.get("JELLYPLEX_IDENTITY", "") == "D" else CID
    uri = os.environ.get("JELLYPLEX_PUBLISH_URI", f"http://{LAN}:{os.environ.get('JELLYPLEX_SERVE_PORT', '32400')}")
    script = os.path.join(_HERE, "enable_remote_access.py")
    if not os.path.exists(script):
        LOG.write(f"    RA cycle: missing {script}\n")
        return
    try:
        out = _sp.run([sys.executable, script, cid, tok, uri], capture_output=True, text=True, timeout=90)
        LOG.write(f"    RA cycle ({mode}): " + " | ".join(out.stdout.splitlines()) + (f" ERR {out.stderr[-200:]}" if out.returncode else "") + "\n")
    except Exception as e:
        LOG.write(f"    RA cycle EXC: {e}\n")
# byte-exact real-PMS decision templates (captured 2026-10-14 from pms-re container,
# same June Launch file; ids/paths transformed, {rsess} = resourceSession hole)
try:
    DEC_XML_TPL = open(os.path.join(_HERE, "fixtures", "decision_xml.tpl")).read()
    DEC_JSON_TPL = open(os.path.join(_HERE, "fixtures", "decision_json.tpl")).read()
except Exception as _e:
    DEC_XML_TPL = DEC_JSON_TPL = None; print(f"WARN: decision templates: {_e}", flush=True)
try:
    MOVIE_XML = open(os.path.join(_HERE, "fixtures", "metadata_video.xml")).read()
except Exception as _e:
    MOVIE_XML = None; print(f"WARN: metadata_video.xml: {_e}", flush=True)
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
         'genre="Sci-Fi" contentRating="PG-13" studio="Fake Studios" duration="89154" originallyAvailableAt="2026-01-01" '
         'addedAt="{now}" updatedAt="{now}" leaf="1">'
         '<Media videoBitrate="6171" audioBitrate="192" audioChannels="2" audioCodec="aac" container="mp4" '
         'duration="89154" height="1080" width="1920">'
         '<Part accessible="1" exists="1" key="/library/parts/1/1/file.mp4" duration="89154" file="{media}" size="70916271" decision="directplay" selected="1">'
         '<Stream codec="h264" bitrate="6171" width="1920" height="1080" frameRate="30" selected="1" default="1" index="0" streamType="1" location="direct"/>'
         '<Stream codec="aac" bitrate="192" channels="2" selected="1" default="1" index="1" streamType="2" language="English" location="direct"/>'
         '</Part></Media></Video>')

# --- playback slice: one REAL mp4 on disk, direct-played by the client -----------------
MEDIA_PATH = os.environ.get("JELLYPLEX_MEDIA",
    "/Users/chris.chiappone/Movies/June Launch Filming Behind the Scenes_Take 2.mp4")
MEDIA_SIZE = 70916271
MEDIA_DURATION_MS = 89154
_PQ_NEXT = [1000]
_PQ_LOCK = threading.Lock()
_PQ_DOC = {}

ROOT = """<MediaContainer size="0" allowCameraUpload="1" allowChannelAccess="1" allowMediaDeletion="1" allowSharing="1" allowSync="1" allowTuners="1" apiVersion="1.2.3" backgroundProcessing="1" certificate="1" companionProxy="1" countryCode="usa" diagnostics="logs,databases" eventStream="1" friendlyName="5ec362814f12" generatorClientIdentifier="7713ec7d54a616a4f10822788f89ed8316319730" generatorHost="http://127.0.0.1:32400" generatorPort="32400" generatorVersion="1.43.4.10903-e5521bd8c" hubFeatures="42928195930" hubSearch="1" itemClusters="1" livetv="7" machineIdentifier="7713ec7d54a616a4f10822788f89ed8316319730" mediaProviders="1" multiuser="1" myPlex="1" myPlexMappingState="mapped" myPlexSigninState="ok" myPlexSubscription="1" myPlexUsername="owner@example.com" offlineTranscode="1" ownerFeatures="1de7284e-8b37-4c7c-8913-84070d6bf101" ownerID="3501679" photoAutoTag="1" platform="Linux" platformVersion="6.12.69-linuxkit" pluginStates="1" pushTransactions="1" restart="0" startTime="1791929000" streamContainingPhotos="1" sync="0" temporary="0" transcoderAudio="1" transcoderVideo="1" transcoderVideoBitrates="60,2000,3000,4000,5000,6000,8000,10000" transcoderVideoResolutions="128,192,320,512,640,720,1080" tvdb1="1" tvdb2="1" tvra="1" unknownPublishErrors="0" upgradeToHTTPSIfSupported="1" username="owner@example.com" version="1.43.4.10903-e5521bd8c" viewContainerClasses="40" walrus="1">
<Directory count="1" key="/library/sections" title="Library"/>
</MediaContainer>"""

ROOT_PROVIDERS = """<MediaContainer size="1" allowsSync="1" canManage="1">
<MediaProvider key="providers.all" type="all" title="All" canManage="1" allowsSync="1" order="0" prompt="false"/>
</MediaContainer>"""

# Full /media/providers XML captured byte-exact from real PMS (pms-re container, 2026-10-14),
# with the content Feature's Directories set to THIS fake's own sections (JellyMovies/JellyTV).
# §0a r7d: the stub above made the app's native drawer sync cache zero section directories
# (plex.ini providers.features[type=content].directories) = the missing chips. Served if file exists.
_XP = os.path.join(_HERE, "xml_bodies", "media_providers.xml")
XML_PROVIDERS = open(_XP, encoding="utf-8").read() if os.path.exists(_XP) else ROOT_PROVIDERS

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
        LOG.write(f"{time.strftime('%H:%M:%S')} [{self.server.tag}]{'[TLS sni=' + (getattr(self.connection, '_srv_sni', '') or '?') + ']' if isinstance(self.connection, ssl.SSLSocket) else '[plain]'} {self.command} {u[:400]} peer={self.client_address[0]} tok={tok} ua={self.headers.get('User-Agent','?')[:40]}\n")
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
        if p in ("/", "/:/prefs", "/myplex/account", "/accounts/1", "/library/sections", "/media/providers") and not token:
            return self.reply(401)
        if p == "/myplex/refreshReachability" and self.command == "PUT":
            # real PMS: 200 empty body when the request carries browser context (Origin);
            # bare tokenless curl gets 403. The pane then just re-reads /myplex/account.
            if not token:
                return self.reply(401)
            # real PMS also fires a fresh async reachability check to plex.tv here
            if RA_FLAG[0]:
                threading.Thread(target=_ra_step, args=("connectivity",), daemon=True).start()
            return self.reply(200)
        if p == "/:/prefs" and self.command == "PUT":
            # §0b: the "Enable Remote Access" toggle = PUT /:/prefs?PublishServerOnPlexOnlineKey=true
            # Real PMS then runs its mapping-publish cycle (servers.xml POST + PUT devices w/
            # natLoopbackSupported + connectivity), after which plex.tv offers relay rows.
            v = (q.get("PublishServerOnPlexOnlineKey") or [None])[0]
            if v is not None:
                RA_FLAG[0] = v.lower() in ("true", "1")
                LOG.write(f"    RA toggle -> PublishServerOnPlexOnlineKey={RA_FLAG[0]}\n")
                if RA_FLAG[0]:
                    threading.Thread(target=_ra_step, args=("full-cycle",), daemon=True).start()
            # persist ANY pref the pane writes (ManualPortMappingMode/Port, friendlyName, ...)
            for k, vs in q.items():
                if k.startswith("X-Plex-") or k == "PublishServerOnPlexOnlineKey" or not vs:
                    continue
                PREFS_OVERRIDE[k] = vs[0]
                LOG.write(f"    PUT pref {k}={vs[0]}\n")
            return self.reply(200, _prefs_doc(want_json), JSON_CT if want_json else "text/xml; charset=utf-8")
        if p == "/accounts/1":
            if want_json and "accounts1" in JB:
                return self.reply(200, JB["accounts1"], JSON_CT)
            return self.reply(200, PANE_ACCTS or mc(1))
        if p == "/:/prefs":
            return self.reply(200, _prefs_doc(want_json), JSON_CT if want_json else "text/xml; charset=utf-8")
        if p == "/myplex/account":
            if want_json and "myplex_account" in JB:
                return self.reply(200, JB["myplex_account"], JSON_CT)
            return self.reply(200, PANE_MYPLEX or mc(0))
        if p == "/media/providers":
            if want_json and "media_providers" in JB:
                return self.reply(200, JB["media_providers"], JSON_CT)
            return self.reply(200, X(XML_PROVIDERS))
        if p == "/":
            if want_json and "root" in JB:
                return self.reply(200, JB["root"], JSON_CT)
            return self.reply(200, X(ROOT))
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
            return self.reply(200, mc(1, (MOVIE_XML or MOVIE.format(now=now, media=MEDIA_PATH))))
        # §0a r4: native-sync surface, served byte-exact from real PMS container captures.
        if (p.startswith("/library/") or p.startswith("/playlists/")) and not token:
            return self.reply(401)   # real PMS 401s unauth /library/* (was: catch-all served it)
        if p == "/library/changestamp":
            if want_json and "T_library_changestamp" in JB:
                return self.reply(200, JB["T_library_changestamp"], JSON_CT)
            return self.reply(200, CHSTAMP_XML or mc(0))
        _seg = p.split("/")
        if p.startswith("/library/sections/") and p.endswith("/prefs") and len(_seg) > 3 and _seg[3].isdigit():
            if want_json and "T_section_prefs" in JB:
                return self.reply(200, JB["T_section_prefs"], JSON_CT)
            return self.reply(200, PREFS_XML or mc(0))
        if p == "/library/all":
            if "T_library_all" in JB:
                return self.reply(200, JB["T_library_all"], JSON_CT)
        if p == "/playlists/all":
            return self.reply(200, JB.get("T_playlists_all", mc(0)), JSON_CT)
        if p in ("/hubs/home/onDeck", "/hubs/home/continueWatching"):
            _k = "T_hubs_home_onDeck" if p.endswith("onDeck") else "T_hubs_home_continueWatching"
            if want_json and _k in JB:
                return self.reply(200, JB[_k], JSON_CT)
            return self.reply(200, mc(0))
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
            return self.reply(200, mc(1, (MOVIE_XML or MOVIE.format(now=now, media=MEDIA_PATH))))
        if p == "/playQueues" and self.command == "POST":
            return self.play_queues(q, want_json)
        _ps = p.split("/")
        if len(_ps) > 2 and _ps[1] in ("playQueues", "playQueue") and _ps[2].isdigit():
            return self.play_queue_get(int(_ps[2]), want_json)
        if p.startswith("/video/:/transcode/universal/decision"):
            return self.transcode_decision(q, want_json)
        if p.startswith("/library/parts"):
            return self.serve_media()
        return self.reply(200, mc(0))

    # ---- playback slice -------------------------------------------------------------
    def play_queues(self, q, want_json, rid=None):
        """POST /playQueues — shape byte-verified against real PMS 1.43.4 capture
        (fixtures/real_playqueue.json): MediaContainer carries playQueueID/
        SelectedItemID/SelectedItemOffset/SelectedMetadataItemID(str)/Shuffled/
        SourceURI/TotalCount/Version; Metadata[0] gains playQueueItemID and its
        Media is MINIMAL (id + Part{id,key,file,size} — no Streams)."""
        import json as _json
        if rid is None:
            uri = q.get("uri", [""])[0]          # server://<cid>/com.plexapp.plugins.library/library/metadata/<id>
            rid = uri.rstrip("/").rsplit("/", 1)[-1] or "1"
        key = {"1": "metadata", "2": "metadata_show", "3": "metadata_episode"}.get(rid, "metadata")
        doc = _json.loads(JB.get(key, JB["metadata"]))
        mcd = doc["MediaContainer"]
        with _PQ_LOCK:
            pqid = _PQ_NEXT[0]; _PQ_NEXT[0] += 1
        mcd.update({
            "playQueueID": pqid,
            "playQueueSelectedItemID": pqid,
            "playQueueSelectedItemOffset": 0,
            "playQueueSelectedMetadataItemID": rid,
            "playQueueShuffled": False,
            "playQueueSourceURI": f"library://x/item/%2Flibrary%2Fmetadata%2F{rid}",
            "playQueueTotalCount": 1,
            "playQueueVersion": 1,
        })
        for m in mcd.get("Metadata", []):
            m["playQueueItemID"] = pqid
            m.setdefault("librarySectionTitle", "JellyMovies")
            m.setdefault("librarySectionID", 1)
            m.setdefault("librarySectionKey", "/library/sections/1")
            if m.get("Media"):                      # trim to the real playQueue shape
                src = m["Media"][0].get("Part", [{}])[0]
                m["Media"] = [{"id": m["Media"][0].get("id", int(rid)),
                               "Part": [{"id": src.get("id", int(rid)),
                                         "key": src.get("key", "/library/parts/1/1/file.mp4"),
                                         "file": src.get("file", MEDIA_PATH),
                                         "size": src.get("size", MEDIA_SIZE)}]}]
        body = _json.dumps(doc).encode()
        _PQ_DOC[pqid] = (rid, body)
        if want_json:
            return self.reply(200, body, JSON_CT)
        mv = (MOVIE_XML or MOVIE.format(now=str(int(time.time())), media=MEDIA_PATH)) if rid == "1" else ""
        xml = (f'<MediaContainer size="1" identifier="com.plexapp.plugins.library" '
               f'mediaTagPrefix="/system/bundle/media/flags/" mediaTagVersion="1786914513" '
               f'playQueueID="{pqid}" playQueueSelectedItemID="{pqid}" playQueueSelectedItemOffset="0" '
               f'playQueueSelectedMetadataItemID="{rid}" playQueueShuffled="0" '
               f'playQueueSourceURI="library://x/item/%2Flibrary%2Fmetadata%2F{rid}" '
               f'playQueueTotalCount="1" playQueueVersion="1">{mv}</MediaContainer>')
        return self.reply(200, X(xml))

    def play_queue_get(self, pqid, want_json):
        """GET /playQueues/<id> — replay the stored queue document."""
        entry = _PQ_DOC.get(pqid)
        if entry is None:
            return self.reply(200, mc(0))
        rid, body = entry
        if want_json:
            return self.reply(200, body, JSON_CT)
        return self.play_queues({}, want_json, rid=rid)
    def serve_media(self):
        """Stream the real MP4 with HTTP Range support (player seeks)."""
        try:
            total = os.path.getsize(MEDIA_PATH)
        except OSError as e:
            LOG.write(f"  media-missing: {e}\n")
            return self.reply(404)
        start, end = 0, total - 1
        rng = self.headers.get("Range")
        code = 200
        if rng:
            try:
                unit, _, spec = rng.partition("=")
                a, _, b = spec.partition("-")
                start = int(a or 0)
                end = int(b) if b else total - 1
                if start >= total or end >= total or start > end:
                    self.send_response_only(416)
                    self.send_header("Content-Range", f"bytes */{total}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                code = 206
            except ValueError:
                pass
        length = end - start + 1
        LOG.write(f"    -> MEDIA range={rng or 'full'} {start}-{end} len={length}\n")
        try:
            self.send_response_only(code)
            self.send_header("X-Plex-Protocol", "1.0")
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(length))
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Connection", "Keep-Alive")
            self.send_header("Keep-Alive", "timeout=20")
            if (self.headers.get("Connection") or "").lower() == "close":
                self.close_connection = True
            self.end_headers()
            if self.command == "HEAD":
                return
            with open(MEDIA_PATH, "rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(1 << 18, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass   # player closed / seeked mid-stream: normal
        except Exception as e:
            LOG.write(f"  media-EXC: {type(e).__name__}: {e}\n")

    def transcode_decision(self, q, want_json):
        """MDE decision response — exact shape of real PMS for a direct-playable
        file (fixtures/real_decision_direct.json): MediaContainer carries
        mdeDecisionCode=1000 + mdeDecisionText + resourceSession, and the Part
        says decision="directplay" selected=true with every Stream location="direct".
        Without the MDE fields the 1.115 desktop player throws unknown 4294967283."""
        import json as _json
        session = q.get("session", ["jellyplex"])[0]
        rsess = self.headers.get("X-Plex-Session-Identifier") or session
        now = str(int(time.time()))
        if want_json and DEC_JSON_TPL:
            return self.reply(200, DEC_JSON_TPL.replace("{rsess}", rsess).encode(), JSON_CT)
        if (not want_json) and DEC_XML_TPL:
            return self.reply(200, DEC_XML_TPL.replace("{rsess}", rsess).encode())
        if want_json:
            mcd0 = _json.loads(JB["metadata"])["MediaContainer"]
            movie = mcd0["Metadata"][0]
            movie.setdefault("librarySectionID", "1")
            movie.setdefault("librarySectionTitle", "JellyMovies")
            movie.setdefault("librarySectionKey", "/library/sections/1")
            md = movie["Media"][0]
            md["id"] = str(md.get("id", 1)); md["selected"] = True
            pt = md["Part"][0]
            pt["id"] = str(pt.get("id", 1))
            pt["decision"] = "directplay"; pt["selected"] = True
            pt.setdefault("optimizedForStreaming", True)
            for s in pt.get("Stream", []):
                s["id"] = str(s.get("id", ""))
                s["streamIdentifier"] = str(s.get("index", s.get("id", "")))
                s["selected"] = True
                s["location"] = "direct"
            doc = {"MediaContainer": {
                "size": 1, "allowSync": "1",
                "identifier": "com.plexapp.plugins.library",
                "librarySectionID": "1", "librarySectionTitle": "JellyMovies",
                "librarySectionUUID": mcd0.get("librarySectionUUID", ""),
                "mdeDecisionCode": 1000, "mdeDecisionText": "Direct play OK.",
                "mediaTagPrefix": "/system/bundle/media/flags/", "mediaTagVersion": "1786914513",
                "resourceSession": rsess,
                "Metadata": [movie]}}
            return self.reply(200, _json.dumps(doc).encode(), JSON_CT)
        xml = (f'<MediaContainer size="1" allowSync="1" identifier="com.plexapp.plugins.library" '
               f'librarySectionID="1" librarySectionTitle="JellyMovies" '
               f'mdeDecisionCode="1000" mdeDecisionText="Direct play OK." '
               f'mediaTagPrefix="/system/bundle/media/flags/" mediaTagVersion="1786914513" '
               f'resourceSession="{rsess}" decision="direct" directlyPlayableParts="1">'
               + MOVIE.format(now=now, media=MEDIA_PATH) + '</MediaContainer>')
        return self.reply(200, X(xml))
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
        if os.environ.get("JELLYPLEX_IDENTITY", "") == "D" or "afdba8bf" in ((getattr(self.connection, "_srv_sni", "") or "") + _host):
            body = (body.replace(CID.encode(), DCID.encode())
                        .replace(UUID.encode(), DUUID.encode())
                        .replace(MID.encode(), D_MID.encode())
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
            # header set + order byte-matches real PMS (verified 2026-10-14 via container
            # curl vs fake): no Server: header, X-Plex-Protocol first, Keep-Alive pair,
            # Cache-Control, Date last. §0a r4: fake used to shout "BaseHTTP/0.6 Python/3.9.6".
            self.send_response_only(code)
            self.send_header("X-Plex-Protocol", "1.0")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Type", ctype)
            self.send_header("Connection", "Keep-Alive")
            self.send_header("Keep-Alive", "timeout=20")
            self.send_header("Cache-Control", "no-cache")
            if (self.headers.get("Connection") or "").lower() == "close":
                self.close_connection = True   # honor client's close (real PMS does)
            _origin = self.headers.get("Origin")   # real PMS echoes CORS only when asked
            if _origin:
                self.send_header("Access-Control-Allow-Origin", _origin)
                self.send_header("Access-Control-Allow-Credentials", "true")
                self.send_header("Access-Control-Allow-Headers", "*")
                self.send_header("Access-Control-Expose-Headers", "X-Plex-Protocol")
            self.send_header("Date", self.date_time_string())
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
            self.send_response_only(204)   # no Server: leak (preflight path, web client only)
            self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin", "*"))
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "*")
            self.send_header("Access-Control-Max-Age", "86400")
            self.end_headers()
        except Exception: pass

def serve_http(port, tag):
    s = ThreadingHTTPServer(("0.0.0.0", port), H)
    s.tag = tag; s.http_port = port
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
    s.tag = tag; s.http_port = port
    ctx = build_ctx()
    s.socket = ctx.wrap_socket(s.socket, server_side=True)
    print(f"TLS {tag} on :{port}", flush=True)
    s.serve_forever()

def serve_dual(port, tag):
    """Accept both TLS and plain HTTP on the same port (like real PMS on 32400)."""
    # dummy bound server object to satisfy handler plumbing (we never use its socket)
    shim = ThreadingHTTPServer(("127.0.0.1", 0), H)
    shim.tag = tag; shim.http_port = port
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
    import sys as _sys
    PORT = int(_sys.argv[1]) if len(_sys.argv) > 1 else 32400
    threading.Thread(target=serve_dual, args=(PORT, "jellyplex"), daemon=True).start()
    time.sleep(1e6)
