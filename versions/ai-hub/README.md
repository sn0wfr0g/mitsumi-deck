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
| `GET /` | PWA shell: status cards, tools, manifest (hot-pink/teal on dark) |
| `GET /manifest.webmanifest`, `GET /sw.js` | installability; shell cached offline, API never cached |
| `GET /api/status` | probed services (kobold/tavern/kokoro/innkeeper/ollama) + VRAM; parallel short timeouts, failures down/? never guessed |
| `GET /api/manifest` | hub name/build/capabilities |
| `GET /api/tools` | ai-* handshake: each known tool ok/stale/missing, plainly |
| `POST /api/events` | append `{"type": ..., ...}` to `~/ai/hub/events.jsonl` |
| `GET /api/events?limit=n` | last n events (corrupt lines counted, skipped) |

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

- Adventure state/choices, library index, tags, characters,
  lights/keyboard endpoints (phase 2; phone choice UI currently
  lives in ai-bedtime's own phone server).
- Real selekta probes, Tailscale Serve reachability, phone PWA
  install/feel.
- systemd user unit for always-on (install step, Jimi's go).
