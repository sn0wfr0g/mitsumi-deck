# ai-bedtime

A standalone, hands-free bedtime narrator for selekta. KoboldCpp writes
continuous prose, Kokoro speaks sentence-sized chunks, and a bounded queue
prepares later chunks while audio plays. No SillyTavern, microphone,
replies, or Continue button.

Reliability first (the v1 live failure): producer errors can never be
swallowed by a full queue, a story that ends before its time limit is an
explicit error rather than a silent "Done", and generation/TTS ride out
empty/short or repeated samples, and transient HTTP failures. A separate
writer thread maintains about 3,000 unspoken characters (~3.5 minutes)
while TTS fills six audio chunks and playback runs; startup does not wait
for the full buffer. A detected story conclusion goes straight to a
brand-new episode prompt (time jump, fresh scheme/problem, seed + bible +
tags + corrections + non-terminal background, never the finished tail);
three empty continuations do the same, and rejected samples are capped
at 18 with concise diagnostics. Exponential backoff is only for
HTTP/service failures (15-minute bounded window).

## Use

```bash
ai-bedtime --check
ai-load Rocinante-12B-v1.1.Q5_K_M.gguf
ai-bedtime
```

Bare `ai-bedtime` in a terminal (or `ai-bedtime --menu`) opens the
MiTSUMi menu (cyan/magenta BBS skin on a color terminal; `NO_COLOR`,
`TERM=dumb`, or a pipe gets the same layout plain), with a live
Kobold/Kokoro status line probed read-only with fast timeouts.
It is organized by how awake you are:

- **SLEEP NOW** — 1 Surprise me (random starter, 120 min, `r` to
  reroll the preview), 2 Resume latest (picks the story up where it
  left off), 3 Same as last time (restarts the last setup from the
  top as a fresh story — even if the last run was a resume, it
  rebuilds from that story's seed/style/tags/custom prompt/
  corrections and leaves the old folder untouched — with a tweak
  screen first: idea, tags, style/mood, custom prompt, starter
  reroll, and 5 Change an aspect — grab the running idea and bend
  it in your words ("same, but move it to the desert"); each change
  rides in as an authoritative correction, stack as many as you
  like, `-` clears them — then the usual time/phone ready screen).
- **NEW STORY** — 4 Pick a mood (Funny / Weird / Cozy / Unhinged /
  Spicy; styles may sit in several moods, nothing is hidden),
  5 My own idea (tag presets — Vegas, cozy, weird, unhinged, clean,
  spicy; clean wins over spicy — plus your own tags), 6 All styles.
  Mood is always optional: on the mood screen, Enter or 8 Skip mood
  goes straight on with no house style (style `custom`, never a
  silent cozy), and 7 Custom prompt takes one free-text line of your
  own mood/style instead. That prompt shows on the ready screen, is
  saved in full with the story (`--custom-prompt`, its own field —
  not the 500-char tags), and clean/nonsexual tags and corrections
  still win over it.
- **STUFF** — 7 Library (Drafts / Library, below), 8 Settings,
  9 Check services, q Quit.

Every new story starts in **Drafts**, menu or CLI alike, and stories
from before shelves existed are drafts too. **7 Library** shows
Drafts and Library with counts, newest first, paged, date / style /
spoken chars (~minutes heard at ~14 chars/second), read from
`state.json` only — story text is never loaded to render a list.
Picking a story gives the same stable numbers every time: 1 Resume,
2 Save to Library (or Move back to Drafts), 3 Rename (a display
title in `state.json`; the folder never changes), 4 Info
(seed/style/tags/dates/progress/shelf), 5 Export transcript (a copy
in `~/ai/bedtime/exports/`, named from title + date, uniquified,
never overwritten), 6 Delete, 7 More like this (the Same-as-last
tweak screen pointed at this story: restart its setup from the top
as a fresh story, tweak idea/tags/style/custom prompt or Change an
aspect, original untouched), 8 Fork (branch at what you have
heard into a new draft — text, bible, corrections, tags, style,
character voices, and chapters carry over, unheard lookahead does
not — then optionally Change an aspect and resume the fork),
9 Character voices (every known character listed with their
current voice; pick one, then pick any Kokoro voice with preview,
persisted in the story's voice map). Delete and **Clear all drafts** (which
lists every draft by name first) need a typed `y` — Enter is always
the safe answer — and only ever move folders to
`~/ai/bedtime/.trash/<timestamp>/`, recoverable by moving a folder
back; there is no empty-trash and nothing is ever `rm`'d. A corrupt
or missing `state.json` still lists as a draft and refuses resume,
rename, and shelving plainly; export and trash still work. Latest,
same-as-last, and `--resume` (latest or named) see drafts and
library, never trash or exports. Renaming or shelving keeps the
story's place in line, so "latest" stays the one most recently
narrated.

Every story path ends on one ready screen: preview, time
(30/60/120/180/other), and phone toggle together; Enter starts,
`b` goes back, `q` / EOF / Ctrl-C exits having started nothing.
Resuming an existing story also shows its shelf there, with `s` to
save it to the Library or move it back to Drafts, and a Recap
toggle (`c`): a short spoken "previously on..." built from the
story bible (characters, places, open threads, current scene; no
extra model call), defaulting on when the story was last played
12+ hours ago and off otherwise. The recap is spoken only — never
written into `story.txt`. CLI: `--recap` / `--no-recap` (default is
the same 12-hour rule).
Settings (off the main path) holds narrator (presets, saved
blends, or All Kokoro voices — the live served list when Kokoro
answers, else the built-in 54, grouped by language with quality
grades where known and preview before committing), ambience,
character voices, volume, speed, Model, Voice preview (hear any
voice say a sample line, changes nothing), Chapters (soft
chapter break every 10/20/30/45 minutes or off, default 20;
remembered, or `--chapter-minutes N`), and Voice mixing studio:
pick any two served voices, balance them 90/10 to 10/90 with
`+`/`-` or digit keys (each adjustment re-previews the mix), and
save the blend by name. Saved blends persist in preferences and
appear in the narrator, character-voice, voice-preview, and
phone pickers; the studio shelf previews, renames, and deletes
them. Assignments store the resolved blend string, so renaming
or deleting a saved blend never breaks a story using it. Model
shows the current Kobold model, Load Rocinante (recommended),
Pick a model from `ai-load --list-json`
(paged, searchable), and "use whatever is loaded" (`--any-model`
for menu runs, remembered). A model switch is never silent — the
menu confirms old -> new first, then runs `ai-load` inheriting the
terminal so its own y/N and VRAM preflight work. Non-Rocinante
models are untested for bedtime; small context may storytell worse.
The menu otherwise only builds ordinary CLI arguments, so every
story path is the same code as the flags below. Any flag skips the
menu entirely, and no arguments without a terminal keeps the old
no-prompt default run (default seed, 60 minutes) instead of hanging
on an unseen menu.

Defaults just work: Mitsumi narrates, character voices on, ambience off,
phone off. Narrator, ambience, volume, speed, the character-voice toggle,
the any-model toggle, and the last menu run are remembered in `~/ai/bedtime/preferences.json` once chosen.

While it plays, type tags and press Enter anytime to steer the next
passage written (buffered audio, usually a few minutes, plays first).
`/tags`, `/clear`, `/pause`, `/resume`, `/phone`, `/help`.
`/save` puts the story playing in the Library, `/draft` moves it back.
`/rewind [minutes]` (default 5) backs up to a sentence boundary
about that far back and replays from there — queued audio is
discarded, the writer pipeline restarts cleanly, and replay counts
toward the sleep timer. `/fork` branches the story at what you
have heard into a new draft (this run keeps playing the original;
resume the fork from the Library to steer it; `--fork STORY`
forks and continues the fork directly). `/voices` lists known
characters and their voices, `/voice Mara af_bella` reassigns one
live, `/chapters` lists chapter breaks so far.

Corrections are stronger than tags: `/fix her name is Mara, not Maria`,
`/fix less dialogue, more walking`, `/fixes`, `/unfix`, `/unfix 2`,
`/unfix all` (`/correct` also works). Up to 20 persist with the story (4,000 characters each; longer input is
rejected whole with an error, never silently truncated),
override seed/bible/tags, and are applied seamlessly without being
mentioned. Adding one drops unspoken writer lookahead and discards an
in-flight stale passage; spoken, playing, queued, and synthesizing audio
is never altered. Launch with repeatable `--fix "text"`. Phone controls
have a separate Corrections section.

```bash
ai-bedtime --phone --ambience rain
ai-bedtime --narrator calm-male --minutes 90
ai-bedtime --resume
ai-bedtime --new --seed "a slow train through desert rain" --ambience train
ai-bedtime --new --style comedy --seed "two bakers, one broken oven, one wedding deadline"
ai-bedtime --new --style vasquez --seed "your cast and setting here"
ai-bedtime --new --style deadpan --starter --minutes 30
```

`--style` (see `--check` for the full list)
is persisted with the story
(old stories are cozy; phone controls can change it). The core prompt is
genre-neutral, and a style is reusable tone/rhythm only — cast,
relationships, and setting always come from seed/bible/tags/corrections.
Cozy is slow/warm/sparse dialogue; comedy is general dialogue-heavy
jokes, conflict, and escalation for any cast; vasquez is the opt-in
original spiky/grotesque cartoon mode (manic doom, filth, non sequiturs,
slapstick, no lessons; no existing characters or quotes); dilworth is
sparse surreal folk-horror; culdesac is petty junk-contraption scam
energy; vaudeville is breakneck puns and in-world patter; grossout is
texture close-ups and emotional whiplash; harbor is rotten storybook
innocence applied wherever the seed is; mundane is an ordinary errand
becoming surreal bureaucracy. Every cartoon style is original and
cast-agnostic: no assumed cast, ages, relationships, or setting, and no
existing characters, quotes, catchphrases, songs, or copied plots.
Twenty adult-animation rhythms join them: deadpan, pulp, multiverse,
retrofuture, spybanter, uncanny, shaman, brutal, psychedelic, satire,
melancholy, punshop, dry, legal, sketch, improv, minimal, darkmoral,
swamp, and monsterdesk. They are unsanitized adult rhythms — profanity
is natural, and sexual humor, dating disasters, sleaze, and explicit
situations are allowed where a scene calls for them, always between
unambiguously adult, consenting characters, never forced into a scene
that wants to be weird instead. Tags or corrections asking clean /
nonsexual override the style. Only the selected style enters a prompt,
so twenty styles cost no more context than one.

`--starter` begins a new story from that style's built-in surprise
starter seed + tags (all twenty adult styles, plus vasquez and the six
cartoon styles; every person an adult with a stated age). Starters are
separate from styles, which stay cast-agnostic. Explicit `--seed` and
`--tags` each win over the starter's; `--starter` needs `--style` and
cannot combine with `--resume`. Example:
`ai-bedtime --new --style deadpan --starter --minutes 30`.

Fantasy is light quests; custom lets seed/tags/corrections define
everything. Style and
corrections sit after the story tail for recency. The sleep curve always
lowers voice speed/volume, but only softens prose for cozy. Profanity in the
cozy/cartoon styles is allowed only when tags/corrections ask for it.

## Features, all degrade gracefully

- **Story bible**: characters, places, open promises, and current scene,
  refreshed on the writer thread only with a comfortable buffer, so it
  can never queue in Kobold ahead of an urgent passage,
  persisted in `state.json`, fed back into every prompt. A failed refresh
  keeps the old bible.
- **Sleep curve**: prose gets slower and less plotty, TTS speed eases
  down ~13%, volume eases down. At the time limit a sentence that
  overruns by a little (up to 20 seconds) finishes under a fade to
  silence instead of cutting mid-sentence; only a big overrun is
  truncated, with a fade. Chunk duration is measured from the WAV
  bytes actually received, not the header: Kokoro-FastAPI ships
  streaming-sentinel (`0xFFFFFFFF`) size fields that stdlib `wave`
  reads as ~89,478 seconds, which once made the fade plan end the
  story after one sentence.
- **Chapters**: every chapter interval (default 20 minutes, Settings
  or `--chapter-minutes`, 0 = off) the narrator softly announces
  "Chapter N. Title." between chunks — title derived from the
  bible/recent text, no model call — and the chapter (number,
  title, offset) is recorded in `state.json`. Chapter 1 announces
  at the start of a fresh story on runs of 5+ minutes. Rewinding
  past a chapter drops it so replay re-announces cleanly.
- **Recap on resume**: see the ready screen above; spoken only,
  never in the transcript, and it does not move the spoken offset.
- **Rewind / fork / more-like-this**: see live commands and Library
  above. Forks are drafts named "<title> (fork)" with
  `forked_from` recorded; originals are never modified.
- **Ambience**: procedural `rain` / `train` / `city` (no assets, no second
  player), mixed low into each WAV with voice headroom and no clipping.
  `--ambience-file loop.wav` uses your own PCM16 loop. Off by default.
- **Character voices**: the model marks quoted dialogue `[[Name]]`;
  only markers immediately before complete quoted dialogue are stripped
  as markup, spans are persisted with exact transcript offsets, and each
  character keeps a stable Kokoro voice. A marker used as a name in
  narration is preserved as that name; ambiguous dialogue stays with
  the narrator. Whitespace and bounded TTS segments always advance the
  offset, with a logged zero-progress guard. Attribution is the model's
  and is not perfect.
- **Narrators and voices**: presets `mitsumi`, `warm`, `soft`,
  `bright`, `calm-male`, `adam`, or any of Kokoro-82M's 54 voices
  (Settings -> Narrator -> All Kokoro voices, or a raw `--voice`).
  Prefix is language + gender: American/British English, Spanish,
  French, Hindi, Italian, Japanese, Portuguese, Mandarin, female
  and male. Non-English voices read English with an accent — a
  feature for characters, labelled in the picker. Quality grades
  are shown where known (af_heart A is the best; am_adam F+ is
  rough). Every picker offers preview (`p`) before committing,
  and Settings -> Voice preview auditions any voice without
  changing anything. Blends use Kokoro-FastAPI's weighted syntax
  (`af_bella(70)+af_sky(30)`; plain `a+b` is an equal mix), built
  in Settings -> Voice mixing studio or the pickers' `x` quick
  blend. Every speech request sends `lang_code` (British voices
  `b`, everything else `a`; blends follow their majority weight,
  equal British/American counting as British): Kokoro-FastAPI
  otherwise infers pronunciation language from the voice prefix
  and phonemizes English as Japanese/French/etc. — with the
  override, accented voices speak English with an accent. A voice
  or blend the server rejects falls back to the narrator voice
  with a plain message instead of crashing narration. Character
  voices are
  assignable per story (Library -> story -> 9 Character voices),
  live (`/voice Name voice-id`), and from phone controls.
- **Phone controls**: opt-in only (`--phone` or type `/phone`), never by
  default. A random short-lived token in the printed link, LAN bind only
  then, no files or shell, bounded requests. Pause (real SIGSTOP,
  mid-chunk, time limit extends), resume, stop, rewind 1/5 minutes,
  fork, tags, corrections, volume, ambience, narrator (presets and
  every served voice), character voices (a picker per known character),
  time left. Settings apply from the next chunk; tags from the next
  passage written.

Stories live in `~/ai/bedtime/<timestamp>-<seed>/story.txt`, with
`state.json` holding seed, tags, corrections, bible, voices, spans, shelf
(`draft`/`library`; missing means draft), an optional display title, and
the exact spoken character offset. Ctrl-C or phone stop leaves the
interrupted chunk unspoken, so resume replays it. Existing v1 stories
resume as-is, as drafts.

`ai-bedtime` never loads, stops, or switches a Kobold model. A normal run
may start the existing `kokoro-tts` Podman container. `--check` changes
nothing.

## Caveats

- Sandbox/mock tested; live Kobold/Kokoro/player/phone behavior is proven
  only by a selekta run.
- Story quality, bible accuracy, and dialogue attribution are
  Rocinante's.
- Procedural ambience is synthesized noise, not a recording; mixing a
  long chunk takes a fraction of a second between chunks.
- Phone controls are plain HTTP on the house LAN with a per-run token;
  anyone with the full link can control that run. Do not port-forward it.
- The clock starts after preflight, so first-generation latency counts
  toward the requested duration. Pausing extends it.
- Integration into the main MiTSUMi menu is not included; ai-bedtime
  has its own menu.
