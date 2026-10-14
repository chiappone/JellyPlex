# Project State — JellyPlex

**Read [`PMS_CONTROL_PLANE_STATE.md`](PMS_CONTROL_PLANE_STATE.md) — it is the
authoritative, current session state.** This file is a durable index of milestones.

## Timeline
- 2026-10-13 — REA evidence: Qt desktop shell rebuild (abandoned; archived at
  `../REA_Plex/`).
- 2026-10-14 — **PIVOT:** JellyPlex = Plex control-plane bootstrap-relay server in
  front of Jellyfin. Same day: control-plane replication PROVEN (claim/cert/token
  for a script-generated identity), presence protocol SOLVED (SSE to pubsub POPs),
  official Plex client dials the fake, and the **library JSON vertical slice
  renders in Plex.app** (Fake Movie detail page).
- 2026-10-14 — repo published-clean: git initialized, secrets redacted to
  git-ignored `pms-re/secrets/`, Qt shell moved out.

## Standing rules
- Do NOT sign out / clean up the live claimed identities until user confirms
  (server tokens are static; see state doc §6 step 5d).
- Working artifacts (keys/captures) live in `~/scratch/pms-re`, never in the repo.
- Next slice: playback path.
