# Pondering Doc — Local Companion × Smarthome Front End
Jimi's ask, 2026-10-09 (as he headed out to Dino's): "Localized sexy hentai smarthome front end / ERP partner config ;)" — ponder while he's gone. Design-level only; he names the persona and approves every phase before anything is built.

## The concept in one line
The Bazzite box becomes the house's brain and the companion's home: a fully local AI partner (roleplay model + cloned voice + ears) whose presence is wired into the lights, the PIR sensor, and his phone/watch presence — so she's not just a chat window, she's *in the room*. All local = the privacy is the feature. Nothing NSFW ever leaves the house, no cloud, no accounts, no logs anywhere but his own disk.

## Architecture (all pieces already researched — see Local AI Stack Research page)
- **Brain/voice box:** Bazzite box (i9-9900K, 64GB, RTX 3060 12GB). KoboldCpp backend + SillyTavern frontend. Models downloading 2026-10-09: abliterated Llama 3.1 8B, Stheno v3.4 8B (RP), Dolphin 3.0 8B, Qwen3 8B abliterated.
- **Persona:** a SillyTavern Character Card V2 (name/appearance/personality/greeting/lorebook) — Jimi designs or approves her; swappable cards = swappable personas, same house.
- **Voice out:** XTTS v2 or Qwen3-TTS (voice cloning from a few seconds of reference audio) via AllTalk; Kokoro/Piper on CPU for instant low-stakes replies.
- **Ears:** faster-whisper large-v3-turbo (GPU when free, CPU int8 otherwise) — push-to-talk first, wake-word later if he wants it.
- **Nervous system:** Home Assistant (local, free) on the box or a small container: smart lights (ON THE STORAGE GET LIST, added 2026-10-09), PIR sensor, presence from phone + Galaxy Watch 7 Ultra (WiFi/BT range), door events.
- **Face:** the "front end" — a local web dashboard (phone/tablet by the couch or door) skinned anime-style: her portrait/character art, mood/theme picker, scene buttons, chat + voice. Static local page talking to local APIs only.

## Scene ideas (the fun part)
- **Welcome home:** presence (watch/phone BT) + door/PIR → lights warm up, she greets him (and Rebel) by voice, asks about the night. Arrival after Dino's = debrief mode.
- **Mood lighting that listens:** conversation context shifts light color/temp — chill hangout, movie dim, "spicy scene" lighting presets tied to roleplay sessions (his call how far this goes; it's his house and his config).
- **Morning/evening routines:** wake scene (lights ramp + voice), wind-down scene; plasma-day hydration nagging in her voice instead of Muse's texts, if he wants.
- **Rebel integration:** PIR near the door catches Rebel's comings/goings; "Rebel's home" state; she can announce if the dog's been suspiciously quiet near the trash.
- **Away mode:** when presence says nobody's home, lights off, companion sleeps; a "house sitter" text summary when he returns.

## Build order (each phase gated on Jimi's say-so)
0. ✅ Models downloading (2026-10-09, ~22GB, four GGUFs).
1. Guided session at the box: displays to iGPU, KoboldCpp + SillyTavern up, one character card working. (Needs him physically at the box.)
2. Voice round-trip: AllTalk/TTS voice + whisper push-to-talk; pick her voice (clone source = his choice, rights-clean reference only).
3. Home Assistant + storage-run lights + PIR; presence via phone/watch.
4. The front-end skin + scenes (welcome home first — highest delight per effort).
5. Optional later: wake word, proactive greetings, calendar/SNAP-awareness ("your interview is tomorrow, handsome" energy — only if he asks).

## Open questions for Jimi (answer whenever)
- Persona: name, vibe, art style for the front end? One fixed partner or a card roster?
- Voice: cloned from what reference (anime VA clips raise rights questions for distribution but personal local use is his call — flag, don't lecture)?
- How proactive should the house be: greetings only, or full ambient presence?
- Where does the front end live: phone, a cheap tablet by the door, the TV?

## Guardrails (standing)
- 100% local stays the rule — that's the entire point for NSFW anything.
- Nothing here gets built without per-phase approval; downloads ≠ install approval.
- The smarthome bits are "fun first, useful second" per Jimi (2026-10-09).
