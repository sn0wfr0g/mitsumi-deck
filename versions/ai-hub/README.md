# ai-hub

The MiTSUMi ecosystem backbone (skeleton). One small always-on
service on selekta; everything else is a client. Tools keep working
standalone — the hub is additive. Design:
`../ecosystem-deep-dive-2026-12-30.md`.

Stdlib-only Python, single file, no external assets, no personal
content in code or fixtures.

## Run

```
ai-hub                 # http://127.0.0.1:8766
ai-hub --port 9000
ai-hub --self-check
ai-hub --manifest
```

Env: `AI_HUB_PORT`, `AI_HUB_ROOT` (default `~/ai/hub`),
`AI_HUB_TOKEN`, `AI_PROBE_TIMEOUT`, service URL overrides
(`AI_KOBOLD_URL` etc.), `AI_BIN_DIR`.

## Endpoints

| Route | What |
|---|---|
| `GET /` | Fun WebUI PWA shell, phone-first big tap targets (hot-pink/teal on dark, zero external assets): PLAY Adventure card (live pending choices from `/api/adventure`, polled; picks happen on ai-bedtime's phone controls), Custom Start card (seed textarea — plain or `##SPEC##` — mode/heat chips, minutes, Start), Library browse (kind filter chips, tappable items, detail = name/kind/shelf/updated/corrupt, bodies never), Tags, Lights buttons (on/off/toggle/brightness via `POST /api/lights`), Services, Tools, Hub. Token prompted once on 401, kept in memory + `sessionStorage` only, sent as `X-Hub-Token` |
| `GET /manifest.webmanifest`, `GET /sw.js` | installability; shell cached offline, API never cached |
| `GET /api/status` | probed services (kobold/tavern/kokoro/innkeeper/ollama) + VRAM; parallel short timeouts, failures down/? never guessed |
| `GET /api/manifest` | hub name/build/capabilities |
| `GET /api/tools` | ai-* handshake: each known tool ok/stale/missing, plainly |
| `POST /api/events` | append `{"type": ..., ...}` to `~/ai/hub/events.jsonl` |
| `GET /api/events?limit=n` | last n events (corrupt lines counted, skipped) |
| `GET /api/library` | read-only index over ai-library roots: counts + name/kind/shelf/mtime/corrupt, no bodies |
| `GET /api/tags` | read-only tag definitions from ai-tags root (per-file JSON or `tags.json` mapping) |
| `GET /api/adventure` | latest story's adventure state (mode/heat/pending/choice log/isolated), read-only |
| `POST /api/lights` | delegate one whitelisted ai-lights command (`on/off/toggle/status/list/brightness/color/temp/scene/effect`); `setup/diag/menu` never reachable; missing tool = 503 plainly |
| `POST /api/start` | Custom Start: `{"seed", "mode": bedtime/adventure/drift, "heat": clean/flirty/spicy/extra/filthy, "minutes": 1-480}` validated, seed written to `~/ai/hub/start-seeds/seed-<stamp>.txt` (never argv), spawns `ai-bedtime --new --seed-file … --mode … --heat … --minutes … --phone-start` detached (`start_new_session`, stdin closed, stdout/stderr appended to `~/ai/hub/start.log`, `PYTHONUNBUFFERED=1`); returns 202 `{pid, status, warning}` — a pending adventure decision warns in `warning`, never refuses; missing ai-bedtime = 503 |
| `GET /api/start/status` | latest phone-controls link parsed from the tail of `~/ai/hub/start.log` (`phone_url`, null until the story prints it); the WebUI polls this after a Custom Start and wires the PLAY card's controls button automatically |

Phase-2 roots mirror ai-library/ai-tags env names (`AI_PROMPT_DIR`,
`AI_BEDTIME_DIR`, `AI_CHARACTERS_DIR`, `AI_TAGS_ROOT`/`AI_TAGS_DIR`,
`AI_PRESETS_DIR`, `AI_PREFS_FILE`), injectable in code for tests.
Missing roots read as empty; corrupt files are flagged, never hidden.
All `/api/*` routes are token-gated when `AI_HUB_TOKEN` is set.

## Auth

Binds **127.0.0.1 only**, always. Optional token: set
`AI_HUB_TOKEN`; API clients send `X-Hub-Token: <token>` or
`Authorization: Bearer <token>` (constant-time compare). The PWA
shell itself is public on localhost; API routes are gated when a
token is set.

## Phone access: Tailscale Serve, NEVER Funnel

Serve shares a local port only with devices on your tailnet, over
real HTTPS on the machine's ts.net name. Funnel is the public
internet. Personal content => **Serve only, ever.**

On selekta (when Jimi says go — not done by this build):

```
# one-time: enable MagicDNS + HTTPS certificates in the Tailscale
# admin console, then:
tailscale serve --bg 8766
tailscale serve status
```

Then open `https://<selekta>.<tailnet>.ts.net` on the phone and
install the PWA. The hub itself stays bound to localhost; Serve is
the only door, and tailnet membership is the login. Set
`AI_HUB_TOKEN` anyway for defense in depth.

Verify before trusting it (on selekta, then phone off home wifi):

```
tailscale serve status        # must show the 8766 proxy, tailnet-only
tailscale funnel status       # must show nothing for this port
curl -s http://127.0.0.1:8766/api/manifest
```

If `funnel status` ever lists the hub port, stop and fix that first:
`tailscale funnel --https=443 off` (adjust port to what status shows).

## Always-on: systemd user unit

`ai-hub.service` in this folder is a systemd **user** unit. Install
(on selekta, Jimi's go — not done by this build):

```
mkdir -p ~/.config/systemd/user
cp ai-hub.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now ai-hub
systemctl --user status ai-hub
journalctl --user -u ai-hub -n 20
```

Linger note: a user unit stops at logout unless lingering is on.
For true always-on (hub up before/without login):

```
loginctl enable-linger $USER
```

Undo: `systemctl --user disable --now ai-hub` and remove the unit
file. Set `AI_HUB_TOKEN` in the unit's `Environment=` line if wanted
— never commit a filled-in token.

## Tool handshake

`/api/tools` generalizes the menu-v4 self-check: for each known
ai-* tool it tries `--manifest` (JSON name/build/capabilities),
falls back to `--help`, and checks required feature flags
(e.g. ai-bedtime must expose `--adventure`, ai-menu `--self-check`).
Present-but-flagless = **stale** (older build installed), absent =
**missing**. Tools should grow `--manifest` over time; ai-hub
itself already answers it.

## Event log

Append-only JSONL at `~/ai/hub/events.jsonl` (root injectable).
Choice made, dial changed, model loaded, story saved — Morning
Paper, library manager, and self-check read the same truth.
Replay = fork/debug. Personal events live on selekta only, never
in git (policy stands).

## Tests

```
python3 -m unittest test-ai-hub
```

Mocked probes/tools, temp event root, real HTTP on an ephemeral
localhost port.

## Not yet / untested live

- Phone choice UI still lives in ai-bedtime's own phone server;
  hub `/api/adventure` is read-only state, picks don't go through
  the hub yet — Custom Start auto-starts that server
  (`--phone-start`) and surfaces its link. Library browse is
  metadata-only; no resume/start-from-library yet. Keyboard
  endpoint not built. Custom Start spawn + phone-link polling
  untested live on selekta/phone.
- Real selekta probes/roots, Tailscale Serve reachability, phone
  PWA install/feel, real ai-lights delegation.
- systemd unit written, not installed/enabled (Jimi's go).
