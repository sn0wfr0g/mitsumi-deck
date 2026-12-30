# Phone body-double blueprint — Dec 29, 2026

Status: PARKED. Life stuff first (job, housing, storage, sell). No build until Jimi says go.

## Idea (Jimi's words, Dec 29, 2026)
Build a body double he can talk to like a phone call, without a credit system or censorship. First thought: host a smaller language model on his Galaxy Z Fold 7. Then: gate it to his home machine (selekta) over a secure connection.

## Architecture options
1. Hybrid (recommended): Fold 7 = thin client (mic, speaker, push-to-talk UI). Tailscale/WireGuard tunnel to selekta. Selekta runs Whisper (ears), local model via KoboldCpp (brain, uncensored tune of his choice), Kokoro (voice). No public ports, auth on.
2. Phone-only fallback: small quantized model (1–4B comfortable on Fold 7's 12/16GB RAM; 7–8B Q4 possible but slow/hot/battery-hungry) for when selekta is unreachable.

## MVP (weekend-ish)
- Tailscale on phone + selekta
- Phone web app / PWA, push-to-talk
- Whisper STT -> model -> Kokoro TTS, sentence-by-sentence streaming
- Persona prompt + simple memory file
- Jimi tests on selekta; code tested before hand-off, he never debugs

## Later (weeks)
- Barge-in / natural interruption, wake word
- Native Android app, reconnect handling
- Richer memory, check-in/body-double modes tied to ai-focus
- Phone-only small-model fallback

## Constraints / honest limits
- Selekta must stay awake, powered, online; Siegel Wi-Fi client isolation is bypassed by outbound tunnel.
- Small models are less smart; uncensored tunes vary in quality.
- Latency and heat are the real enemies, not feasibility.
- Existing ai-focus (Phase 1 built Dec 22, 2026, not uploaded) is desktop check-ins, distinct from this phone talk loop; merge later if wanted.

## Next step when unparked
Confirm Tailscale account/devices, pick model + voice, build MVP push-to-talk loop.
