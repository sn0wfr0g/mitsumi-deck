# ai-bedtime — Choose Your Own Adventure mode (spec, 2026-12-30)

Design principle (Jimi, 2026-12-30): completely open-ended, uncensored
integrity. The only hard boundary is adult cast. Everything else —
heat level, tags, dials, redefine, choices — is Jimi's control, not
an app guardrail: heat ceilings and clean tags exist because HE sets
them per story and can change them live, never imposed by the app.

Jimi's ask: like bedtime story, but pauses to steer with 3–5 choices of
varying direction / alignment / intensity / sexuality, integrated with
the phone aspect, one option always "insert your own."

## Core loop
1. Narrator tells a passage (shorter than bedtime chunks: ~150–250 words,
   ends on a decision point, never mid-sentence).
2. Pause. Present 3–5 choices, each tagged so the steering is legible:
   - Direction: where the story goes next
   - Alignment: kind / neutral / selfish / wicked (within story rules)
   - Intensity: cozy / tense / dark / wild
   - Heat: clean / flirty / spicy / explicit (adult cast only; clean
     tags/corrections always override)
   Example choice line: "2. Follow her into the greenhouse [curious ·
   tense · flirty]"
3. Jimi picks by number, taps on phone, or types his own ("insert your
   own" is always the last option, plus free text anytime).
4. Choice is recorded in story state (choice log = story bible input),
   narrator continues. Uniform fields stay sticky: /tags /twist /focus
   etc. still work mid-adventure.
5. Auto mode: if no pick within N seconds (configurable, default off /
   sleep-safe), narrator picks the "storyteller's choice" and keeps
   going — so it can still put him to sleep hands-free.

## Phone integration
- Existing opt-in phone controls get a choice screen: big tap targets,
  one per choice, plus a text box for insert-your-own.
- Phone buzzes/vibrates once at a decision point (optional, default on
  while awake mode, off in sleep mode).
- Works from bed: no keyboard needed; number keys on selekta too.
- If phone disconnects, story pauses at the decision, never auto-picks
  unless auto mode is on.

## Choice types — Jimi defines the axes (2026-12-30)
- Choice "kinds" are user-definable axes, not fixed. Built-in axes:
  direction, alignment, intensity, heat. He can add his own axes
  (e.g. weirdness, romance, danger, comedy, lore, Rebel-chaos) and
  retire ones he doesn't care about.
- Per axis: on/off, weight (how often it drives a choice), and range
  (e.g. heat capped at flirty; alignment never below neutral).
- Per story or global: set at story start, changeable live with
  /choices (e.g. `/choices heat=spicy weirdness=high alignment=off`).
- Presets: Cozy, Spicy, Dark, Chaotic, Romantic, Lore-hound — one tap
  sets axes+weights; his own presets saveable by name.
- NSFW preset ladder (adult cast only, clean tags/corrections always
  override, heat ceiling per story still binds):
  - Flirty: tension, teasing, fade-to-black.
  - Spicy: explicit-adjacent, on-page desire, light detail.
  - Extra Spicy: fully explicit, choices steer acts/positions/pacing.
  - Filthy: Extra Spicy + dirty talk axis weighted high, taboo-adjacent
    (within adult/consenting rules) choices offered.
  - Each level also sets choice flavor: at higher levels more choices
    are heat-driven, fewer are plot-driven; ratio settable.
  - Live step up/down: /heat flirty|spicy|extra|filthy|clean anytime;
    stepping down takes effect next passage, no argument.
- Always-include slots: e.g. always one "insert your own", always one
  wild card, always one choice that follows his current /focus.
- Choice count 3–5 settable; fewer when sleepy (drift mode = 3).
- Quickfire/spec field: ##CHOICES## line carries the setup, sticky
  like every other uniform field.

## Choice generation
- Local model generates choices from story state + tags + heat ceiling.
- Choices must differ in kind, not just wording: at least one safe, one
  bold, one sideways/weird, one character-driven.
- Heat choices never exceed the story's set ceiling; clean stories get
  no heat axis at all.
- "Reroll choices" option (r) if none of them grab him.
- Undo last choice (u): rewind one passage + choice, like /rewind.

## Character isolator (2026-12-30)
- Isolate one character: choices, focus, and narration weight shift to
  them; other cast recedes to background until released.
- Per-character alignment dial: set/adjust an isolated character's
  alignment (kind ↔ neutral ↔ selfish ↔ wicked), plus optional dials:
  affection toward Jimi's character, boldness, honesty, heat toward
  Jimi's character. Dials move gradually in-story unless he slams one.
- Dials are definable (2026-12-30): Jimi creates his own dials — name,
  low-end label, high-end label, default value, category — saved in a
  dial library like tags, attachable per character or per preset.
  Built-ins (alignment, affection, boldness, honesty, heat) are just
  starter dials; retire/rename/redefine freely. Range -5..+5, shown
  as words on phone sliders. Dial definitions carry a meaning line
  the model uses, same as definable tags.
- Redefine is free-form: any field, any value, applies next passage.
  (Cast remains adult-only — that's a hard boundary, not a setting.)
- Commands: /isolate <name>, /release, /align <name> <value>,
  /dial <name> <dial> <value>. Phone: tap a cast chip to isolate,
  sliders for dials.
- Choice generation respects dials: an isolated wicked character gets
  wicked-flavored choices; choices that would break a dial are tagged
  as such so he steers knowingly.
- Cast sheet in story bible shows current dials; changes logged in
  choice log so forks keep their own character states.
- Adult cast only for heat dials; clean stories hide heat dials.

### Isolate mode, expanded (2026-12-30)
- Voice select in isolate: assign/change the isolated character's
  Kokoro voice (flat Female/Male picker, preview p<n>, blends x<n>,
  friendly names) — her lines then speak in her voice, narrator keeps
  the story voice. Per-character voices persist in cast sheet; a
  "dialogue mode" toggle: narrator-only vs cast voices for dialogue.
- Redefine character: edit any field live — name, age (adult only),
  look, outfit/wardrobe, personality, speech tics/vocabulary, backstory
  hooks, relationship to Jimi's character, kinks/limits (adult),
  secrets. Redefine applies next passage; narrator bridges naturally
  ("she'd changed…") or silently, his toggle. /redefine <name> opens
  the sheet; phone shows editable fields.
- Savable characters: save an isolated (or any cast) character to a
  character library (~/ai/characters/), with dials, voice, wardrobe,
  relationship state, and history notes. Load into any story as cast;
  duplicate/variant saves ("Mina — wicked arc"); export/import JSON;
  FORMAT SPEC ##CAST## can reference library names.
- Character memory: saved chars remember past stories (one-line
  memories he approves), so a favorite returns knowing him.
- Relationship web: pairwise affection/tension between cast members,
  viewable as a simple list; isolating shows her web slice.
- Scene tools in isolate: change setting/outfit/time for her scene,
  freeze others ("meanwhile" cutaway), or pull another character in.
- Character-driven choices: while isolated, at least one choice is
  generated from her dials/goals ("what she wants"), tagged [her move].
- Quick cast: spin a new character from tags/preset in isolate mode
  without leaving the story; save her if she clicks.

## Tag library — personalized, definable tags (2026-12-30)
- Build-off-tags is the core creation flow: a character/story/scene is
  spun from a tag set; tags are first-class, saved, reusable.
- Tag library (~/ai/tags/): his personal tags with definitions — each
  tag = name + meaning line the model actually uses (e.g. "stockings:
  sheer nylon stockings, worn deliberately, noticed often"), category
  (look / outfit / personality / kink / setting / mood / relationship),
  aliases, and default weight.
- Definable tags: create/edit/delete in isolate mode or library menu;
  a tag used in a story can be saved to library on the spot ("keep
  that tag"). Duplicate/near-duplicate warning on save.
- Tag presets: named bundles (e.g. "rooftop party girl", "shy
  librarian", "filthy favorite") = tags + dials + heat level + voice
  preference; one tap builds a character, then tweak in isolate.
- Tag weights & locks: weight a tag up/down per character; lock a tag
  so redefine/reroll never drops it; negative tags (avoid-list) are
  tags too, with the same library treatment.
- Tag inheritance: saved character carries her tags; loading her into
  a story merges character tags + story tags, conflicts flagged.
- Tag search/filter in picker (type to narrow, like voice picker);
  recently-used and favorites lead.
- Quickfire/spec: ##TAGS## resolves library tags by name, unknown
  tags pass through as plain text and offer to save after.
- Phone: tag chips, tap to toggle, long-press to edit definition.

## Modes
- Adventure (awake): pauses every passage, phone buzz, full steering.
- Drift (sleepy): pauses every 3 passages, auto-pick after 60s.
- Bedtime (existing): no pauses. Same story can switch modes live
  (/mode adventure|drift|bedtime).

## State / persistence
- Choice log saved with story (draft/library like existing stories).
- Resume lands exactly at the pending decision with choices intact.
- Export includes choices taken, so a run can be replayed/forked:
  fork from any past choice = alternate timeline branch.

## What else (brainstorm, 2026-12-30)
- Dice / fate: optional randomizer on a choice (success/partial/fail)
  with visible roll; luck dial per story.
- Inventory & props: items picked up become choice enablers ("use the
  brass key" only appears if he has it); wardrobe as inventory.
- Map / locations: named places with state; travel choices; revisit
  places changed by earlier choices.
- Time & calendar in-story: day/night, deadlines, events approaching;
  choices cost time.
- Stats-lite: charm/nerve/stamina meters that gate bold choices;
  regenerate by resting — game feel without spreadsheet.
- Achievements / endings gallery: endings reached unlock titles;
  "bad end" rewinds to last choice instead of killing the run.
- Director's commentary: after a choice, optional one-line narrator
  aside on why that mattered; toggleable.
- Replay / novelize: export a finished run as a clean story (choices
  woven in), EPUB/text; shareable version strips heat on request.
- Co-op pass-and-play: phone passes between two people alternating
  choices (later; single-player first).
- Ambient layer: ai-lights scene colors + keyboard effects sync to
  mood/heat; ambience tracks per setting.
- Voice input: speak insert-your-own from bed (Whisper local);
  "choose two" spoken picks.
- Sleep handoff: adventure → drift → bedtime auto-deescalation by
  timer or no-input; morning recap of where the story paused.

## Saved prompts & library manager (2026-12-30)
- One manager over everything saved: prompts (~/ai/prompts/), stories
  (drafts/library), characters (~/ai/characters/), tags (~/ai/tags/),
  tag/choice presets, voice blends. Deck entry + `ai-library` command.
- Unified browse: type filter (all/prompts/stories/characters/tags/
  presets/blends), search-as-you-type, sort (recent/name/most-used),
  favorites pin to top.
- Per item: preview (fields/tags/heat/voice), use now (start story /
  load character / apply preset), edit, duplicate/variant, rename,
  export (JSON/text/FORMAT SPEC), delete-to-trash (recoverable, typed
  confirm for library items), usage count + last used.
- Cross-links: a prompt shows characters/tags it references; a
  character shows stories she appears in; broken references flagged.
- Bulk: multi-select tag/untag, export bundle (one tarball = whole
  library backup), import bundle with conflict prompt (keep/rename/
  replace, never silent overwrite).
- Hygiene: duplicate/near-duplicate finder, orphan tags, stale drafts
  (age shown, no auto-delete), corrupt-file listing with repair hint.
- Phone: same manager as a simple list, tap to use, swipe actions
  later. Manager never starts generation by accident: Use = explicit.

## Build order
1. CLI adventure loop in ai-bedtime (passage → choices → pick/insert).
2. Phone choice screen on existing phone controls.
3. Auto/drift timer + mode switching.
4. Choice log, undo, fork-from-choice.
Tests mocked like existing ai-bedtime suite; install only on his go.
