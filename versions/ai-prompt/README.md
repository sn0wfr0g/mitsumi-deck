# ai-prompt

A standalone local prompt generator. It turns a story, a rough
concept, or tags alone into a reusable prompt — title, main
ready-to-paste prompt, seed, cast/world notes, tags, and custom
notes — for whatever purpose you name: a bedtime story, a roleplay
opening, a character, an image, a writing prompt, anything.

It uses the model KoboldCpp already has loaded. It never loads,
stops, or switches a model. ai-bedtime is only an optional consumer:
"Send to ai-bedtime" hands the finished prompt to ai-bedtime's
existing CLI if it is present, and nothing here modifies ai-bedtime.

## Use

```bash
ai-prompt            # MiTSUMi menu
ai-prompt --check
ai-prompt --concept "a motel radio tuned one day ahead"
ai-prompt --story ~/stories/radio.txt --purpose "image prompt" --focus "the dial"
ai-prompt --tags-only "rain, train, adult conductor" --format md --save
```

Menu: **1 From a story** (text file, pasted text ending with `END`
on its own line, or a Bedtime draft/library story as just one
possible input), **2 From a concept**, **3 From tags only**,
**4 Saved prompts**, q Quit.

Story mode first asks fidelity (close / **loose, the Enter default**
/ inspired-by) and what to keep (cast, world, plot, or vibe only;
Enter keeps cast + world). Then every source gets the same short
optional screen, Enter skipping each field: Purpose (default
"general story prompt"), Tags (story mode included), Focus on,
Avoid, Twist/change, Custom prompt/tone.

Long stories are chunked to the loaded model's context and
summarized in rounds with progress lines — nothing is silently
truncated, and the summary is cached so Reroll never rereads the
story. Stories are summarized and transformed, not reproduced in
long verbatim passages. Clean/nonsexual instructions override the
source, tags, and tone; any sexual content stays between
unambiguously adult, consenting characters. Mangled local-model
output gets bounded repair retries, and a failure keeps your typed
inputs on a retry/back screen.

Preview actions: **1 Reroll, 2 Edit** (any field, no regeneration),
**3 Save prompt, 4 Export** (plain text also printed copyable,
Markdown, JSON, or clipboard via `wl-copy` only if present —
otherwise plain text is saved and printed, never a failed run),
**5 Send to ai-bedtime** (optional handoff, style `custom`, never a
silent cozy; full tags and notes ride in `--custom-prompt`).

Saved prompts are JSON under `~/ai/prompts/` (summary included,
never the full pasted story), exports under `~/ai/prompts/exports/`.
Both are uniquified; nothing is silently overwritten.

CLI flags mirror the menu: `--story FILE`, `--concept`, `--tags-only`,
`--load FILE`, `--purpose`, `--tags`, `--focus`, `--avoid`,
`--twist`, `--tone`/`--custom-prompt`, `--fidelity`, `--keep`,
`--format txt|md|json`, `--save`, `--export txt|md|json`,
`--bedtime`, `--check`.

Install with `./install.sh`: it backs an existing
`~/.local/bin/ai-prompt` up to `.old` and starts or loads nothing.
