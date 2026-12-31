# ai-library — MiTSUMi library manager

One manager over everything saved: prompts, stories, characters,
tags, presets, voice blends. Stdlib-only Python CLI. Browsing never
starts generation; `use` prints the exact command, `--run` launches.

Personal content is read at runtime from `~/ai/...`; none is bundled
with this code. Favorites/usage live in `~/ai/library-state.json`,
not inside content files. Deletes go to recoverable `~/ai/.trash/`;
library-shelf stories need typed-name confirmation.

## Usage

```
ai-library list [query]        browse (favorites pinned)
ai-library --type tags list    type filter: prompts/stories/characters/tags/presets/blends
ai-library --sort most-used list
ai-library pick                interactive: type=filter, number=preview,
                               u<n>=use, f<n>=favorite, q=quit
ai-library show <ref>          preview + cross-links (broken refs flagged)
ai-library use <ref> [--run]   print (or run) the use command
ai-library edit <ref>          open in $EDITOR
ai-library duplicate <ref> [new name]
ai-library rename <ref> <new name>
ai-library favorite <ref>
ai-library delete <ref> [--confirm <exact name>]
ai-library export <ref> --format text|json|spec [--out path]
ai-library bundle <out.tar.gz> whole-library backup
ai-library import <bundle>     keep/rename/replace per conflict
ai-library hygiene             duplicates, near-dupes, orphan tags,
                               stale drafts, corrupt files, broken refs
```

`<ref>` is a list number, exact name, or unique substring.

## Roots (flag > env > default)

| Section | Flag | Env | Default |
|---|---|---|---|
| prompts | `--prompts-dir` | `AI_PROMPT_DIR` | `~/ai/prompts` |
| stories | `--bedtime-dir` | `AI_BEDTIME_DIR` | `~/ai/bedtime` |
| characters | `--characters-dir` | `AI_CHARACTERS_DIR` | `~/ai/characters` |
| tags | `--tags-dir` | `AI_TAGS_DIR` | `~/ai/tags` |
| presets | `--presets-dir` | `AI_PRESETS_DIR` | `~/ai/presets` |
| blends | `--prefs-file` | `AI_PREFS_FILE` | `~/ai/bedtime/preferences.json` |
| state | `--state-file` | `AI_LIBRARY_STATE` | `~/ai/library-state.json` |
| trash | `--trash-dir` | `AI_TRASH_DIR` | `~/ai/.trash` |

Missing roots are empty sections, never a crash. Corrupt JSON is
listed as corrupt with a repair hint, never hidden or auto-fixed.

## Format assumptions

- Prompts: ai-prompt JSON (`result.title/prompt/seed/notes/tags/
  custom_prompt`, `inputs`, `summary`).
- Stories: folder per story with `state.json` (`title`, `shelf`
  draft|library, `seed`, `tags`) + `story.txt`.
- Characters/presets/tags: one JSON per item with `name`; tags also
  read a `tags.json` mapping at runtime.
- Blends: `voice_blends` mapping in bedtime `preferences.json`.
- Export `spec` renders FORMAT SPEC v2 fixed order, dash for empty.

## Tests

`python3 -m unittest test-ai-library` — temp-dir fixtures, invented
content only.

## Build-off actions (2026-12-31)

`g<n>` in the picker is build-off (the old g): story → resume /
fork-and-resume / continue as adventure / novelize; prompt,
character, tag, preset, blend → start bedtime/adventure/drift.
Direct keys: `r<n>` resume, `k<n>` fork, `a<n>` adventure,
`n<n>` novelize, `b<n>` bedtime, `d<n>` drift, `u<n>` default.
CLI: `ai-library use <ref> --action fork|adventure|novelize|start
--mode bedtime|adventure|drift --minutes N --dry-run|--run`.
Default print-only; `--run` launches, `--dry-run` never does.
Novelize writes `exports/<slug>-novel.md` beside the story.
