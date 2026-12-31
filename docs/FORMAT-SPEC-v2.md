# FORMAT SPEC — v2 (Jimi, 2026-12-22)

Fixed order. Nothing before ##TITLE##. Nothing after ##END##. One code block, no prose outside it.
Headings double-hashed, uppercase, one per line, never merged, never reordered.
A field with nothing to say gets a dash, not deletion.

##TITLE##
##CAST##
##SETTING##
##PURPOSE##
##TAGS##
##FOCUS##
##VOICE##
##BEATS##
##OPTIONAL##
##AVOID##
##TWIST##
##AFTERMATH##
##TONE##
##LENGTH##
##MODE##
##HEAT##
##CHOICES##
##MINUTES##
##STORY##
##OPTIONS##
##END##

- TITLE: one line label, plain/descriptive, no subtitle/wordplay.
- CAST: fixed blocks of fact, never action. Girl (name, age, appearance top-down, build, temperament, tics), man (name, age, job, one marker, three adjectives, how he behaves toward her), narrator (three adjectives, what they do, the one thing they never do). Three entries minimum, that order.
- SETTING: location, props, hazard, recurring sound. 1-3 lines.
- PURPOSE: 2-4 sentences, what it is and where it goes. No dialogue, no clothing list.
- TAGS: comma list, no line breaks. Standing set first, setting set second. Validator rule 37 (HEURISTIC) audits only the setting/action set for use in BEATS or OPTIONAL; the standing set is exempt because category tags can never be word-matched in BEATS. The standing set is a closed, explicit list in the validator (`_SPEC_STANDING_TAGS` in ai-bedtime): pairing tags (`F/M`, `M/F`, `F/F`, `M/M`, …) plus category tags such as `Adult`, `Explicit`, `PWP`, `Smut`, `Established Relationship`, rating/genre/form/relationship-status/point-of-view categories (`Mature`, `Erotica`, `One-Shot`, `AU`, `Canon`, `First Person`, …). A tag not in that set is audited, however abstract it feels; new categories are added to the list in the open, not by widening the heuristic. Rule 37 matching is stemmed with a small closed synonym map for act tags (`_SPEC_TAG_SYNONYMS` in ai-bedtime), so beats read like beats: `Fingering` is used by “fingers”, `Clit Play` by “clit”, `Oral Sex` by “mouth”/“goes down”, `Slow Penetration` by “pushes into her slowly”, `Multiple Orgasms` by “comes the first time” + “comes again”. Generic filler (`play`, `sex`) carries no audit weight alone. The audit corpus is BEATS, OPTIONAL and SETTING, so a setting tag used in SETTING (e.g. `Evening` in “late evening”) counts.
- FOCUS: 4-6 sentences on what prose must spend words on. Contradiction, clothing damage in order, one size beat, one prop, one narrator tell.
- VOICE: allowed vocabulary, tics, banned words, phrases she repeats verbatim.
- BEATS: one line per rung, in order, 6-10 lines. Validator rule 16: max two sentences per beat, second sentence capped at eight words.
- OPTIONAL: comma list of what piece may use but isn't obliged to. Anything not listed here and not in TAGS still considered available.
- AVOID: permanent avoidances first, then setting-specific.
- TWIST: 3-4 sentences, hazard made real, nothing structural.
- AFTERMATH: 3 sentences, her state, what she notices, what she complains about; ends on a request, not a conclusion.
- TONE: 4-6 sentences, register, line length, her tics, narrator's manner.
- LENGTH: target and ceiling, two numbers.
- MODE: (added 2026-12-31) one word — `bedtime` (never pauses, pure narration), `adventure` (pauses every passage for 3-5 tagged choices), or `drift` (pauses every 3 passages, auto-picks after the drift timeout). Dash = default (bedtime, or whatever the menu/CLI picked).
- HEAT: (added 2026-12-31) the intensity slider, one word or its number: `clean`/`0` (warmth, held look, no sexual content), `flirty`/`1` (teasing, kiss offered/stolen, implied), `spicy`/`2` (clear desire, touching with intent, acts begun not detailed), `extra`/`3` (acts named plainly, no graphic detail; `extra-spicy` also parses), `filthy`/`4` (crude/explicit, kink already in TAGS, consenting adults — never gore/cruelty by itself). `2/4` form also parses. Setting HEAT in the spec is explicit: it overrides a CHOICES preset's heat, and even `clean`/`0` then counts as a deliberate ceiling. Dash = unset (preset/default heat, not a ceiling over a sexy prompt).
- CHOICES: (added 2026-12-31) the range of adventure/drift choices, same grammar as live `/choices`: an optional preset name and/or `axis=value` pairs, commas optional, preset applies first and pairs override it. Presets (closed enum, exactly one; an unknown preset is dead, validator rules 24/27): `cozy` (clean), `romantic` (flirty), `dark` (spicy, dark axis weighted — the one that unlocks extreme choices), `chaotic` (spicy, weirdness), `lore` (clean, lore; `lore-hound` also parses), `hard` (resolves the hard preset below; sets TONE/AVOID/VOICE only, never heat/count/drift/axis), and the heat ladder `flirty`/`spicy`/`extra`/`filthy`. Pairs: an axis name from the closed axis enum (direction/alignment/intensity/heat/romance/dark/weirdness/lore/dirty-talk/chaotic/hard) `=0-5` weight or `off|low|med|high|max|on`, or `axis=name:value` / `axis=name`; `count=3-5` choices per decision; `drift=<seconds>` drift auto-pick timeout (0 = never); `heat=<level|0-4>`. Example: `##CHOICES## dark count=5 drift=45 alignment=off`, `##CHOICES## hard count=4 drift=40 alignment=off axis=hard:2`, or just `##CHOICES## romantic`. Dash = defaults.
- MINUTES: bare integer, narration minutes.
- PRESET: (added 2026-12-31) extra quickfire field, NOT a 22nd heading. `##PRESET##` + `hard` may sit anywhere — standalone before ##TITLE##, between fields, after ##END##, anywhere in a seed, or as a live paste / `/preset hard` / `--style hard`. The validator allows it anywhere and ignores it for the 21-heading order; an unknown preset name hard-fails. Hard defaults: TONE "Filthy, flat, dry. No warmth. Lines short. Narrator reports actions."; AVOID "Romance, affection, feelings stated, her becoming articulate, anyone explaining the sex, soft landing."; VOICE "crude anatomical terms. Banned: sweet, tender, gentle, warm, butterflies, lovely, overwhelming, blur."; core: do not soften, no feelings/warm/butterflies/sweet endings, she never becomes articulate, he never explains, crude anatomical words, report actions not sensations, every orgasm plain, scenes end practical not tender. Merge: preset first, explicit TONE/AVOID/VOICE in the spec overwrite field by field, never stacked. Dedupe: ##PRESET## hard + ##CHOICES## hard + --style hard are three routes to one resolution, counted once. The preset sets TONE/AVOID/VOICE only — never HEAT/MODE/LENGTH/MINUTES/count/drift/axis. `/preset` bare shows it, `/preset -` clears preset direction/defaults (explicit fields kept).
- STORY: close third, present tense, narrator parenthetical asides one per beat, her dialogue italic, his plain.
- OPTIONS: (added 2026-12-31) one-shot listener-written choice set for the NEXT adventure decision, presented verbatim, consumed once, then normal choice generation resumes. One option per line, or pipe-separated on one line (mixing allowed); optional numbering/bullets; optional trailing [tag · tag] per option; max 8 options; dash = none. Also works as a quickfire field anywhere in a seed, as a live ##OPTIONS## paste, as `/options a | b [tags] | c` live (`/options clear` drops a queued set, bare `/options` shows it), or as `--options "a | b | c"`. Example:
  ```
  ##OPTIONS##
  Ask her to stay for one more drink [bold · flirty]
  Walk her to the door like a gentleman [gentle]
  Tell her exactly what you were thinking [filthy]
  ```
- ##END##: double-hashed like every heading, own line, no punctuation. (Canonical per Jimi 2026-12-22; parsers still accept bare END.)

MODE/HEAT/CHOICES also work as quickfire fields anywhere in a seed, as a live `##FIELD##` paste mid-story, and live as `/mode`, `/heat <level|0-4>`, `/choices ...`. On start the applied values print as `Spec mode: ...` / `Spec heat: ...` / `Spec choices updated: ...`; an invalid value prints plainly and leaves that setting unchanged. An explicit CLI flag (`--mode`/`--adventure`/`--heat`/`--choices`) wins over the spec field it names.

Changed from v1: OPTIONAL added; pass-out, unconscious use, fixed damage ladder now optional not compulsory. STORY moved to end so scaffolding precedes it. OPTIONS and MODE/HEAT/CHOICES added 2026-12-31.
