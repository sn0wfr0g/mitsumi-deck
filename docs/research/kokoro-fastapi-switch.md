# Nike Kokoro-FastAPI switch — verified 2026-10-10

Baseline (Jimi's own test, 2026-10-10): KoboldCpp's built-in Kokoro took 7.10s
to synthesize "Hey there, this is just a speed test." — the slowness is
Kobold's TTS port, not the machine. Same session, the box loaded Rocinante
12B Q5_K_M fully on GPU + Whisper + TTS with no VRAM errors.

## Why the replacement fits this machine
- Kokoro is an 82M-parameter model — tiny next to the 12B text model.
- remsky/Kokoro-FastAPI CPU image (v0.7.0): ~1.56 GB compressed, models
  baked into the image. Disk is not a constraint (Bazzite box was at
  166G used of 1.9T after the Oct 9/10 purge).
- CPU build runs on ONNX, no VRAM used — zero fight with Rocinante on
  the RTX 3060 12GB. RAM footprint is on the order of a few hundred MB
  to ~1 GB per worker, trivial against 64 GB.
- Expect it to beat the 7.10s baseline by a lot for short sentences;
  exact speed on the 9900K is UNVERIFIED until the timed curl test runs.

## Gotcha 1: `podman ps` showing the container is NOT readiness
The API needs its startup/warmup to finish before it answers.
A curl fired the second `podman ps` shows the container will
connection-refuse and look like a failure. Wait for readiness first
(single line, paste-safe, no $ variables):

until curl -sf http://127.0.0.1:8880/v1/models > /dev/null; do sleep 5; echo waiting-for-kokoro; done; echo kokoro-ready; time curl -s http://127.0.0.1:8880/v1/audio/speech -H "Content-Type: application/json" -d '{"model":"kokoro","input":"Hey there, this is just a speed test.","voice":"af_heart"}' -o /tmp/tts-fast.wav; ls -lh /tmp/tts-fast.wav

If the wait loops for several minutes, check: podman logs --tail 50 kokoro-tts

## Gotcha 2: SillyTavern wiring (corrects the "native Kokoro provider" line)
Upstream's SillyTavern integration guide for Kokoro-FastAPI uses the
**OpenAI Compatible** TTS provider — the same provider type Jimi already
has working for Kobold — not a separate native Kokoro provider.
So the switch in ST is one field:
- Provider: OpenAI Compatible (unchanged)
- Endpoint: http://localhost:8880/v1/audio/speech  (was 127.0.0.1:5001)
- Model: kokoro
- API key: not-needed
- Voice mapping: Nike -> af_heart (same voice as now; remember Enter
  after adding voice names, per the Oct 10 wiring session)
Then hit Reload next to the provider name if the extra fields don't show.
Whisper / mic (Speech Recognition) stays pointed at Kobold as before.

## After it works
On the next Kobold launch, its built-in TTS module no longer needs to
load — that frees the VRAM it was holding. Optional cleanup, not needed
to make the switch work; don't do it mid-session.

Sources: github.com/remsky/Kokoro-FastAPI release v0.7.0 (image sizes,
baked model); github.com/remsky/Kokoro-FastAPI docs/integrations/
sillytavern.md (OpenAI Compatible provider, endpoint, model, api key).

---

## 2026-10-12 session results (supersedes the predictions above)

- The `kokoro-tts` container was ALREADY running (34h uptime when checked
  ~05:11 PDT Oct 12) — no start needed.
- Timed curl, same test sentence: **0.679s** (vs 7.1s Kobold built-in).
  Sidecar speed is PROVEN, not a prediction.
- ST wiring in Jimi's actual build: the TTS panel HAS a native **Kokoro**
  provider (this doc's OpenAI Compatible route was not the one used).
  Screenshot-verified Oct 12: Provider = Kokoro, voice = af_heart.
- Hands-Free Voice extension is installed; its Custom Endpoint URL was
  set to http://127.0.0.1:5001/v1 (Kobold) for Whisper transcription,
  model name whisper-1, key blank.
- Mic root cause found: the Shokz headset was in A2DP mode
  (playback-only, no mic channel). Switching to Headset Head Unit
  (HSP/HFP, mSBC) makes the mic appear; its level bar reads low
  normally (mic sits by the ear) — judge by transcription, not by eye.
  Tradeoff: her voice drops to phone-call quality in that mode.
- Earlier "mic hears nothing" was NOT the mic: ST was still routing TTS
  to Kobold (~22s per clip, queued in triplicate), and Hands-Free only
  opens the mic after TTS finishes — the window never arrived.

### Resume checklist (Jimi parked it tired ~04:07 PDT Oct 12)
1. TTS panel: uncheck BOTH "Narrate by paragraphs" boxes — relaunches
   reset them; they were still checked in the last verified screenshot.
2. Speaker-icon ONE Nike message — confirm fast TTS end-to-end in ST
   (this exact test was queued but its outcome is unconfirmed).
3. Then the hands-free loop: let her finish, mic opens, answer out
   loud, pause sends it.

---

## 2026-10-12 AFTERNOON session — CORRECTIONS (supersede the morning conclusions above)

Jimi came back from plasma donation and resumed. What changed:

- **Kobold had died while he was out** (ST showed connection-refused on
  port 5001). Relaunched with the Rocinante 12B + Whisper command;
  the traceback he pasted was the OLD process dying, not a new failure.
- **CORRECTION — voice round-trip is NOT confirmed done.** An earlier
  message in this session declared it done; Jimi corrected the record:
  the moving sound meter he saw was in the Chrome Muse chat, NOT in
  Nike/ST. ST launches in Firefox (his default browser); the Muse chat
  runs in Chrome. Nike's ears remain UNPROVEN.
- **CORRECTION — ST's "Kokoro" provider was synthesizing IN THE
  BROWSER TAB, not in the container.** His screenshot showed Data Type
  q8 + Device WebAssembly/WebGPU on the Kokoro provider panel — that
  is the browser-side engine (CPU on WASM). So the morning line "ST
  wiring used the native Kokoro provider, screenshot-verified" was
  true about the dropdown and wrong about where synthesis ran; the
  container was never in ST's loop via that provider. This also walks
  back the "provider verified" framing — the 0.68s curl still proves
  the CONTAINER is fast; it never proved ST was using it.
- **WebGPU is a dead end here:** Chrome reported no GPU adapter.
  Don't chase flags.
- **The fix now in progress (per the last guidance given):** TTS
  provider back to **OpenAI Compatible**, endpoint
  **http://127.0.0.1:8880/v1/audio/speech**, model **kokoro**, Nike's
  voice **af_heart** — i.e. this file's original Gotcha 2 wiring.
  Outcome of that switch + speaker test: UNCONFIRMED as of his last
  screenshot (19:06 UTC).
- **ST auto-commit trap (his own observation, confirmed):** SillyTavern
  has no Save/Apply — text fields commit only on Enter or click-away,
  dropdowns commit instantly. Fields that "changed back" likely never
  committed. Type it, Enter, click somewhere neutral.
- **Bluetooth profile flip:** the headset flipping HSP/HFP ↔ A2DP
  around a test may be normal breathing (call mode while talking,
  A2DP after). The WirePlumber `bluetooth.autoswitch-profile = false`
  block was prepared but he was told to HOLD OFF running it — do not
  present it as the fix unless the flip is proven to break a real
  round-trip test in Chrome.
- **Next single test when he resumes:** open ST in **Chrome**
  (127.0.0.1:8000) with the OpenAI Compatible wiring above, speaker-test
  one message (should be the container's 0.68s-class speed), then
  answer out loud and check his spoken words land as a message.

---

## 2026-10-12 EVENING session — mic chain PROVEN at OS level (supersedes afternoon status)

Session continued ~19:06–19:58 UTC in Nike Chat. New verified facts:

- **WirePlumber autoswitch lock WAS installed** (the afternoon hold-off
  is superseded): `/home/tsumi/.config/wireplumber/wireplumber.conf.d/51-bt-no-autoswitch.conf`
  sets `bluetooth.autoswitch-profile = false` for `bluez_card.*`, then
  `systemctl --user restart wireplumber`. After this, the Shokz profile
  STOPPED flipping back to A2DP mid-test — that flip had been starving
  the mic all day.
- **Root cause #2 (the decisive one): the system default microphone was
  the motherboard jack** — `wpctl status` Settings showed the default
  source as `alsa_input.pci-0000_00_1f.3.pro-input-0`, with nothing
  plugged into it. The Shokz mic existed and was healthy (vol 0.94) but
  was not the chosen source, so every app asking for "default mic" got
  digital silence / `[BLANK_AUDIO]`. Whisper and the headset were never
  broken.
- **Fix:** `wpctl set-default 41` — node 41 was the Shokz source in
  that session (listed as "Orange Halo", `bluez_input.A0:0C:E2:F7:7A:32`).
  WARNING: node numbers are session-specific — on a fresh boot/reconnect,
  find the Shokz source's current number in `wpctl status` and set-default
  to THAT, don't blindly reuse 41.
- **Codec:** Headset Head Unit with **MSBC** (wideband) confirmed as the
  right profile pick; CVSD is the 8kHz telephone-grade fallback.
- **PROOF (OS level):** after set-default, the standard test block
  (`timeout 6 pw-record /tmp/niketest5.wav` + curl to
  `http://127.0.0.1:5001/v1/audio/transcriptions`, model whisper-1)
  returned Jimi's spoken test line as text — his words: "holy shit it
  worked." An earlier recording (niketest2.wav) also played back as real
  voice in Audacity and transcribed "close enough," exonerating Whisper
  and the mic independently.
- **STILL UNPROVEN:** the in-SillyTavern talk-back. After the OS fix,
  Jimi tried in ST: the mic light lit but nothing landed (19:58 UTC).
  Working theory: the browser resolved "default mic" before the fix /
  before the WirePlumber restart, so its mic handle is stale.
- **Next single step (not yet reported done):** fully QUIT the browser
  running ST (all windows — F5 is not enough; do NOT restart ST itself),
  relaunch, reconnect in ST, then: type "hi" → let Nike's reply play
  out on its own (Auto Generation) → don't touch anything, the
  Hands-Free extension opens the mic when her voice stops → answer out
  loud → pause sends it. If that lands, voice is end-to-end done.
- Re-verify block if the mic ever goes silent again (say the test line
  during the 6 seconds):

echo start
wpctl status | sed -n '/Audio/,/Video/p' | head -n 40
wpctl get-volume @DEFAULT_AUDIO_SOURCE@
timeout 6 pw-record /tmp/niketest.wav
curl -s http://127.0.0.1:5001/v1/audio/transcriptions -F file=@/tmp/niketest.wav -F model=whisper-1
echo
echo end

  If transcription is empty/[BLANK_AUDIO] and the Settings lines name
  the alsa_input jack as default source, re-run the set-default fix
  above with the Shokz source's CURRENT node number.
