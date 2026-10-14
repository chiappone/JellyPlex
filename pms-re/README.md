# pms-re — Plex Media Server control-plane & client-compatibility research

The working core of **JellyPlex**: proof that a *non-Plex process* can hold a claimed
Plex identity, appear online (presence) in the official cloud, be dialed by official
Plex clients over `*.plex.direct` TLS, and render a real library UI — with no PMS
binary involved. Jellyfin becomes the media backend behind this API surface later.

Authoritative session state, findings and resume playbook:
**[`../PMS_CONTROL_PLANE_STATE.md`](../PMS_CONTROL_PLANE_STATE.md)** (secrets redacted —
local-only values in `secrets/CREDENTIALS.md`, git-ignored).

## Layout

```
server/
  jellyplex_server.py        PMS-compatible server (HTTP+TLS on :32400, dual-detect, SNI dual-cert,
                             JSON/XML content negotiation, real WebSocket notifications w/ 10 s pings)
  pubsub_client.py           Presence: replays PMS's /sub/eventsource/ SSE subscribe against pubsub.plex.tv
                             (presence=1 ⇔ stream open — proven 2026-10-14)
  connection_publisher.py    Keeps cloud connection list = LAN-only raw http URI + httpsEnabled=1
                             (loopback entries poison the Android native resolver — see file header)
  section_reporter.py        servers.xml heartbeat w/ Directory children (informational; real PMS
                             also 422s and chips appear without it)
  e2e_check.py               27-assert vertical-slice suite against a running server (both identities)
  json_bodies/               JSON fixtures served by jellyplex_server.py — shapes captured byte-exact
                             from real PMS 1.43.4 (pms-re container + remote server via Plex relay)
```

Working artifacts (keys, certs, pcaps, mitm captures, ground-truth `shapes/`) live in
`~/scratch/pms-re` and are intentionally **not** in this repo.

## Running the vertical slice (this machine)

```sh
cd pms-re/server
/usr/bin/python3 jellyplex_server.py &                      # :32400 HTTP+TLS dual
python3 pubsub_client.py <accountID> <cid> <token> <name> --minutes 1440 &   # per identity
python3 connection_publisher.py <cid> <token> &                               # per identity, LAN-only
python3 e2e_check.py                                        # 27 asserts, both identities
```

Prereqs per identity: claimed machineIdentifier + server token + Plex-issued
`*.plex.direct` cert (see state doc §1/§3 for the exact claim→publish→certificate
sequence — it's all scriptable, proven with `scriptedD`). TLS bundle paths are
env-configurable (`PMS_TLS_BUNDLE`, `PMS_D_CERT`, `PMS_D_KEY`; defaults = scratch dir).

## What is proven end-to-end (2026-10-14)

- Claim/exchange/publish/certificate issuance for a 100% script-generated identity.
- Presence without any PMS process (pure-Python SSE subscriber).
- Official Plex for Mac client (QtWebEngine) dials the fake, passes its connection
  test, holds an authenticated notifications websocket, and **renders the "Fake
  Movie" library + detail page** from the JSON fixtures in `server/json_bodies/`.

## Not yet done

- Playback (`/library/parts` file serve + transcode negotiation) — next slice.
- Jellyfin backend mapping, token-refresh observation, event catalogue, cleanup/sign-out.
