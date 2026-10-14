# Project State — JellyPlex (was: REA Plex Rebuild / Qt shell)

**SUPERSEDED 2026-10-14:** the Qt shell below is abandoned. JellyPlex's new direction is a
Plex control-plane bootstrap-relay server (custom PMS-compatible daemon + claimed Plex identity
in front of Jellyfin). Authoritative state: **PMS_CONTROL_PLANE_STATE.md** (secrets, captures,
resume playbook). Everything below is legacy context only.

Last updated: 2026-10-13 (JellyPlex pivot session)

## What it is now
Plex-styled desktop shell backed by a **Jellyfin server**
(user's: https://chiaflix.cc — Jellyfin 12.2.0 "ChiaFlix"). Target `jellyplex`
(bundle dev.rea.jellyplex). The Plex web-client loading path is gone;
NanoServerManager/URL (plex.direct) moved to `src/legacy-plex/` (unreferenced).

## Architecture
- `src/JellyfinClient.{h,cpp}` — QWebChannel object `api` + QNAM REST bridge.
  Login (/Users/AuthenticateByName; token persisted in QSettings, domain
  com.JellyPlex.JellyPlex), generic GET/POST by rid->callback, playback
  control into MPVEngine, /Sessions/Playing* progress reports.
- `src/JellyPlexSchemeHandler.{h,cpp}` — serves `ui/` at jellyplex://app/
  (dir baked as JELLYPLEX_UI_DIR; POST_BUILD copies ui/ into the bundle).
- `src/WebController.{h,cpp}` — injects qwebchannel.js (path baked
  QC_WEBCHANNEL_JS) + bootstrap defining window.jf (promise wrapper).
  TWO views: main SPA + transparent player HUD overlay (`#/player` route),
  HUD parented into the mpv surface (native-over-native compositing).
- `ui/index.html + app.{js,css}` — Plex-styled SPA: connect/login screen,
  home (hero + Continue Watching/Up Next/Latest rails), library grids with
  sort chips, details + season/episode browser, search, player HUD.
- Playback: playUrl = /Videos/{id}/master.m3u8?api_key (or /Audio/{id}/...);
  mpv loadfile via playRequested; Esc = shell backstop exits player mode.
  Hand-off of last-played id to the HUD via localStorage (separate
  browsing contexts; sessionStorage would NOT be shared).

## Bugs fixed this session (all verified by relaunch + screenshot)
1. **SIGBUS at startup (the "crashes right away")**: scheme handler passed a
   STACK QFile to job->reply(); Chromium's IO thread reads it asynchronously
   -> dangling pointer. Heap-allocate + deleteLater on aboutToClose.
2. **`[object Promise]` in the Server field**: Qt6 qwebchannel.js turns
   value-returning Q_INVOKABLEs into async Promises. serverUrl/accessToken/
   hasSession/volume are now Q_PROPERTYs (sync, NOTIFY-driven); image URLs
   are built in JS from those properties.
3. **QWebEngineUrlScheme::registerScheme must run BEFORE QApplication** —
   done in main() (Qt 6.12's Syntax enum has no HostAndRequiredAuthority;
   using Syntax::Host + defaultPort 443).
4. Kept from black-screen session: LAZY native mpv surface (ensureSurface on
   first playback) — still untested with real video until step 2 below.

## Manual click-through checklist (NEXT — needs user's credentials)
1. Sign in at https://chiaflix.cc -> home rails + artwork load (image URLs
   carry api_key; verify posters/backdrops render over HTTPS through the
   scheme page).
2. Play a movie end-to-end: HLS into mpv, HUD scrub/pause/volume, resume
   points reported; also exercises lazy-surface + HUD child compositing.
3. Series details -> season chips -> episode play; audio/music path.
4. Sign out, relaunch, confirm persisted session auto-login.

## Build & run
Configure once: `cmake -B build -DCMAKE_PREFIX_PATH="/opt/homebrew/opt/qt;/opt/homebrew" -G Ninja`
Build: `cmake --build build`
Run: `./build/jellyplex.app/Contents/MacOS/jellyplex --disable-updater`
CDP: --web-inspector sets QTWEBENGINE_REMOTE_DEBUGGING=32499 AFTER app ctor
so it did NOT take effect last session — if CDP is needed, move the qputenv
into main() before QApplication (same ordering lesson as registerScheme).

## Env caveats (unchanged)
- Netskope + CyberArk EPM fake-success TCP connects to closed loopback ports;
  "server answered" probes can be phantoms. Verify with lsof/process checks.

## 2026-10-14 milestone (control plane)
- Git repo initialized; active research code lives in `pms-re/` (fake PMS server +
  pubsub presence client + byte-exact JSON fixtures). Library JSON vertical slice
  RENDERED in official Plex client (Fake Movie detail page) — see state doc §0.
- Secrets were redacted out of `PMS_CONTROL_PLANE_STATE.md` before the first commit;
  local-only values in git-ignored `pms-re/secrets/CREDENTIALS.md`.
