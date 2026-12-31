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
##STORY##
##OPTIONS##
##END##

- TITLE: one line label, plain/descriptive, no subtitle/wordplay.
- CAST: fixed blocks of fact, never action. Girl (name, age, appearance top-down, build, temperament, tics), man (name, age, job, one marker, three adjectives, how he behaves toward her), narrator (three adjectives, what they do, the one thing they never do). Three entries minimum, that order.
- SETTING: location, props, hazard, recurring sound. 1-3 lines.
- PURPOSE: 2-4 sentences, what it is and where it goes. No dialogue, no clothing list.
- TAGS: comma list, no line breaks. Standing set first, setting set second.
- FOCUS: 4-6 sentences on what prose must spend words on. Contradiction, clothing damage in order, one size beat, one prop, one narrator tell.
- VOICE: allowed vocabulary, tics, banned words, phrases she repeats verbatim.
- BEATS: one line per rung, in order, 6-10 lines.
- OPTIONAL: comma list of what piece may use but isn't obliged to. Anything not listed here and not in TAGS still considered available.
- AVOID: permanent avoidances first, then setting-specific.
- TWIST: 3-4 sentences, hazard made real, nothing structural.
- AFTERMATH: 3 sentences, her state, what she notices, what she complains about; ends on a request, not a conclusion.
- TONE: 4-6 sentences, register, line length, her tics, narrator's manner.
- LENGTH: target and ceiling, two numbers.
- STORY: close third, present tense, narrator parenthetical asides one per beat, her dialogue italic, his plain.
- OPTIONS: (added 2026-12-31) one-shot listener-written choice set for the NEXT adventure decision, presented verbatim, consumed once, then normal choice generation resumes. One option per line, or pipe-separated on one line (mixing allowed); optional numbering/bullets; optional trailing [tag · tag] per option; max 8 options; dash = none. Also works as a quickfire field anywhere in a seed, as a live ##OPTIONS## paste, as `/options a | b [tags] | c` live (`/options clear` drops a queued set, bare `/options` shows it), or as `--options "a | b | c"`. Example:
  ```
  ##OPTIONS##
  Ask her to stay for one more drink [bold · flirty]
  Walk her to the door like a gentleman [gentle]
  Tell her exactly what you were thinking [filthy]
  ```
- ##END##: double-hashed like every heading, own line, no punctuation. (Canonical per Jimi 2026-12-22; parsers still accept bare END.)

Changed from v1: OPTIONAL added; pass-out, unconscious use, fixed damage ladder now optional not compulsory. STORY moved to end so scaffolding precedes it.
