# MiTSUMi ecosystem deep dive (2026-12-30)

Jimi's ask: other concepts that contribute well; an app using
Tailscale to phone home; a Linux app frontend; Blood to tinker.

## The shape that fits

One small always-on hub on selekta (`ai-hub`), everything else is a
client. Today each tool is a CLI island; the hub gives them one
state/event backbone without rewriting them.

- ai-hub: stdlib Python HTTP service on 127.0.0.1 only. Endpoints:
  status (probed services/model/VRAM), adventure state + choices,
  library index, tags, characters, dials, lights/keyboard, jobs.
  Tools keep working standalone; hub is additive.
- Event bus: append-only JSONL event log (choice made, dial changed,
  model loaded, story saved). Morning Paper, library manager, and
  self-check all read the same truth. Replay = fork/debug.
- Manifest + handshake: every ai-* tool reports name/build/capabilities
  (`--manifest` JSON). Menu self-check generalizes: stale sections,
  missing flags, version skew named plainly. (Started in menu-v4.)

## Phone home via Tailscale

- Tailscale Serve, NOT Funnel: Serve shares a local port only with
  tailnet devices, real HTTPS on the ts.net name, identity headers;
  Funnel is public internet. Personal content => Serve only, ever.
  `tailscale serve --bg 8765` style; hub stays bound to localhost.
- Phone client = PWA served by ai-hub: installable, offline shell,
  choice tap targets, isolate sliders, library browse, lights,
  status. No app store, no account, tailnet is the login.
- Push-ish alerts without a server: phone polls hub on tailnet;
  decision-point buzz via vibration API while PWA open. True push
  needs a relay — skip until proven needed.
- Wake/sleep: hub can request model load (ai-load) from phone;
  selekta sleep/wake-on-LAN is a later, separate decision.

## Linux frontend

Options ranked for selekta (Bazzite/KDE):
1. PWA in a window (same code as phone) — one frontend, two screens.
   Cheapest, consistent, hot-pink skin carries over.
2. Tauri shell around the PWA — native window, tray, global hotkey,
   notifications; Rust toolchain cost.
3. GTK4/libadwaita native — best KDE/GNOME feel, most work, second
   codebase.
4. Blood pkg/ui (GPU native + web from same code) — tinker lane, see
   below; pre-alpha, not the foundation.

Recommendation: PWA first, Tauri wrapper when tray/hotkey earns it.

## Blood tinker lane

Facts: pre-alpha (v0.0.19 Dec 22, rapid breaking releases), native +
WASM, ownership without lifetimes, typed effects, pkg/ui native GPU
UI + pkg/tui + pkg/ui/web, bundled agent SKILL.md + `blood guide`,
unaudited crypto/TLS, ownership checker gaps. Tinker, don't found.

Tinker plan (sandboxed, selekta-safe):
1. Install in a container/toolbox, never system-wide; pin version.
2. Hello + property test + effects fake (their tutorial path).
3. Rebuild one tiny real thing: ai-tags resolve CLI or menu self-check
   in Blood; compare lines, build time, agent friction vs Python.
4. pkg/ui window showing hub status (read-only) — same code to web.
5. Verdict gate: only adopt for a leaf tool if it beats Python on
   something Jimi feels (startup, UI, WASM size). Core stays Python.

## Other ecosystem concepts, ranked

1. **Story bible graph** — characters/places/promises as linked
   records; isolate and library read/write the same graph; continuity
   errors flagged (dead character walks in).
2. **Model router** — per-task model picks (narrator Rocinante, choice
   generator small/fast, card forge) with VRAM budget; ai-load stays
   the only loader.
3. **Voice pipeline service** — Kokoro + blends + per-character voices
   behind hub endpoint; phone/desktop/bedtime share one voice state.
4. **Ambient sync** — lights/keyboard follow scene mood/heat via hub
   events; room becomes the scene.
5. **Backup/sync** — library bundle export on a schedule to storage
   drive; personal content encrypted, never in git (policy stands).
6. **Notification digest** — hub events -> Morning Paper section;
   no new ping channels.
7. **Plugin manifests** — third-party ai-* tools declare entries;
   menu builds sections from manifests + self-check verifies them.
   Kills stale-section class of bug permanently.
8. **Session recorder** — adventure runs export as novelized story +
   choice log; endings gallery.
9. **Body-double hook** — hub status feeds the ADHD body-double app;
   same event log, no new silo.
10. **Offline-first phone cache** — library/tags/characters readable
    on phone without selekta awake; writes queue and sync.

## Build order proposal

1. ai-hub skeleton + manifest/handshake + event log (Python).
2. PWA phone client on Tailscale Serve (choice UI moves here).
3. Desktop PWA window; Tauri only if tray/hotkey wanted.
4. Blood tinker in container, leaf-tool verdict.
5. Bible graph + model router as hub features.
