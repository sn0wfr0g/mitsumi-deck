# ai-tags — MiTSUMi tag library

Personal, definable tags for build-off-tags character/story creation.
A tag = name + meaning line (the text the model actually uses) +
category (look/outfit/personality/kink/setting/mood/relationship/
other) + aliases + default weight, with negative (avoid) and locked
flags. One JSON per tag under `~/ai/tags/`; presets (tags+weights+
dials+heat+voice) under `~/ai/tags/presets/`; deletes go to
`~/ai/tags/.trash/` (recoverable).

**Personal content rule:** this code ships no tags. Jimi's tags are
read at runtime on selekta only and never committed.

## Usage

```
ai-tags list [filter] [--category C]
ai-tags search FILTER
ai-tags show NAME
ai-tags add NAME --meaning TEXT [--category C] [--alias A] [--weight W]
            [--negative] [--lock] [--force]
ai-tags edit NAME [--meaning TEXT] [--weight W] [--negative|--positive]
            [--lock|--unlock]
ai-tags delete NAME
ai-tags resolve "tag1 x2, tag2, unknown"
ai-tags preset list|show|save|delete|apply ...
ai-tags export FILE / import FILE [--on-conflict keep|rename|replace]
```

Root: `--root` > `$AI_TAGS_ROOT` > `~/ai/tags`.

Duplicate names are refused (edit or `--force`); near-duplicates
(similar name or meaning) warn on save. `resolve` is the ##TAGS##
resolver: known tags become meaning lines with weights, negatives
become AVOID lines, unknown tags pass through as plain text with an
offer-to-save note.

## Integration points

- **ai-bedtime quickfire/spec:** `##TAGS##` line -> `TagLibrary.resolve_text()`
  (import or shell out to `ai-tags resolve`).
- **Character isolate:** preset apply returns tags+dials+heat+voice;
  locked tags survive redefine/reroll; character save carries her tags,
  merge conflicts flagged by caller comparing resolved names.
- **ai-library:** tags root `~/ai/tags/` already scanned there.
- **Menu-v4:** add a MAKE entry dispatching `ai-tags list` when installed;
  self-check ACTION_COMMANDS gains `tags: ai-tags`.
- **Phone (phase 2):** tag chips tap-toggle, long-press edit definition.

## Tests

`python3 -m unittest test-ai-tags` — 8 tests, invented fixtures only.
