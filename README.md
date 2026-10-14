# JellyPlex

Plex **control-plane bootstrap-relay server**: a non-Plex process that holds a claimed
Plex identity (`*.plex.direct` TLS, pubsub presence), speaks the PMS-compatible client
API, and fronts **Jellyfin** (`chiaflix.cc`) as the media backend — so official Plex
clients accept and use a server that contains no Plex Media Server binary.

- **Authoritative state / resume playbook:** [`PMS_CONTROL_PLANE_STATE.md`](PMS_CONTROL_PLANE_STATE.md)
  (read this first; secrets redacted — local values in git-ignored `pms-re/secrets/CREDENTIALS.md`)
- **Research code:** [`pms-re/`](pms-re/README.md) — fake PMS server, pubsub presence
  client, byte-exact JSON fixtures captured from real PMS 1.43.4

## Proven end-to-end (2026-10-14)

1. Identity claim → publish → Plex-issued certificate, fully scripted (`scriptedD`).
2. Cloud presence without any PMS process (pure-Python SSE subscriber).
3. Official Plex for Mac client dials the fake over TLS, passes its connection test,
   holds the notifications websocket, and **renders a library + detail page**
   ("Fake Movie") from JSON fixtures.

## Next

Playback (`/library/parts` file serve + transcode negotiation) → Jellyfin mapping →
specs + implementation notes.

## Layout

| Path | What |
|---|---|
| `pms-re/server/` | `jellyplex_server.py` (PMS-compat API surface), `pubsub_client.py` (presence), `json_bodies/` fixtures |
| `PMS_CONTROL_PLANE_STATE.md` | findings, wire specs, identities, gotchas, playbook |
| `~/scratch/pms-re` (not in repo) | keys, certs, pcaps, mitm captures, ground-truth shapes |
| `../REA_Plex/` | archived legacy Qt desktop shell (abandoned) |
