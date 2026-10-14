# JellyPlex

> **⚠️ PIVOT 2026-10-14:** this repo's active work is the **Plex control-plane
> reverse-engineering and PMS-compatible server** in [`pms-re/`](pms-re/README.md)
> (resume via [`PMS_CONTROL_PLANE_STATE.md`](PMS_CONTROL_PLANE_STATE.md)).
> The Qt desktop shell described below is **legacy — do not extend**; `re-workspace/`
> (proprietary-binary evidence) is git-ignored.

A faithful reimplementation of **Plex for macOS** (`tv.plex.desktop` 1.112.0) shell,
built purely from reverse-engineering evidence gathered with REA (Ghidra decompilation
of the shipped arm64 binary + artifact inspection of the bundle). Evidence IDs cited in
`re-workspace/FINDINGS.md`; symbol inventory in `re-workspace/demangled.txt`.

## What the RE revealed (architecture we mirror)

Plex Desktop is **not Electron**. It is a Qt 6 Widgets/QML C++ shell that:
1. hosts the Plex Web client (bundled `web-client/index.html`, webpack SPA v4.156.0)
   in a **QtWebEngine** view with UA = `"%1; %2; %3"` (appName; appVersion; macOS product name)
2. embeds a native **libmpv** player (`MPVEngine`, `vo=libmpv` → QQuickFramebufferObject;
   our rebuild attaches mpv to a native QWidget surface — documented deviation)
3. embeds a **"nano" Plex Media Server** (`PlexMediaServer.framework`; our rebuild
   *discovers* a local server on 32400 instead of redistributing PMS — licensing)
4. handles `plex://` deep links, `.plex.direct` hostname→IP conversion, media keys,
   mpv.conf/input.conf user customization, an updater, and per-server settings.

## Modules (class-for-class)

| Original (demangled)      | Rebuild file                | Fidelity |
|---------------------------|-----------------------------|----------|
| `Application`             | `src/Application.{h,cpp}`   | QTimer-deferred setup singleton, exact ctor shape (ev_cb7ebb15…) |
| `BaseWebController::getUserAgent` | `src/WebController.cpp` | exact format string (ev_67444c0d…) |
| `WebController::navigateProtocol` | `src/WebController.cpp` | plex:// → `#!/provider/tv.plex.provider.discover/details?key=%2Flibrary%2Fmetadata%2F` (ev_c3ae89b6…, immediates byte-decoded) |
| `URL::{Is,Convert}PlexDirectURL` | `src/URL.h`              | verbatim port incl. 7-dash IPv6 / 3-dash IPv4 rule (ev_4bec9cf1…, ev_1210a7dd…) |
| `MPVEngine::setupMPVParams` | `src/MPVEngine.cpp`       | all 13 options, same values/order (ev_742a8ed2…) |
| `MPVEngine::readMPVConf`   | `src/MPVEngine.cpp`       | mpv.conf from AppData |
| `NanoServerManager::startNanoServer` | `src/NanoServerManager.cpp` | same flow minus embedded PMS (ev_c9aede17…) |
| `Paths::Get*`              | `src/Paths.h`              | AppData/logs/cache/resource mapping |
| `InputManager` / `AppleMediaKeysInput` | `src/InputManager.{h,cpp}` | remap persistence; media keys via Qt |
| `CommandParser` flags      | `src/main.cpp`             | `--url --web-inspector --disable-splash --disable-updater --update-channel` |
| PlayerCover.qml click→fullscreen | `src/PlayerWindow.cpp` | double-click behavior ported |

## Build & run (macOS, Apple Silicon)

```sh
brew install qt mpv cmake ninja pkg-config
cmake -B build -G Ninja -DCMAKE_PREFIX_PATH="/opt/homebrew/opt/qt;/opt/homebrew"
cmake --build build
./build/plex.app/Contents/MacOS/plex
```

Requires a Plex Media Server reachable on 127.0.0.1:32400 (or use `--url http://host:port/web`).
Verified: builds clean, launches, discovers a live server on 32400, renders the web client.

## Deliberate deviations
- Widgets + QStackedLayout instead of full QML shell (MPVPlayer.qml / PlayerCover.qml ports)
- mpv attaches to NSView (`vo=gpu`) instead of libmpv-render into an FBO (same libmpv, simpler path)
- No bundled web client, PMS binary, Widevine CDM, or Sparkle updater (not redistributable)
- `--chromium-*`/`--disable-system-decoders` flags parsed but partially no-ops
