# Mitsumi menu v2 — design prep

Status: **background design only, 2026-12-14. Nothing built for selekta,
nothing installed, no live file read or touched in this pass.**

Jimi's ask: make the `ai-*` menuing system better tuned for the whole local-AI
setup — prettier, tasteful alternating colors, header, links vs text, tips,
and which models are for what.

This keeps the earlier, still-unapproved PLAY / MAKE / MODELS / SYSTEM shape
and adds the presentation and model-guide layer. **Mitsumi** is the name in
labels; the underlying `ai-nike` command stays exactly as it is.

## Non-negotiables

- The menu is a **dispatcher and display layer only**. Existing commands keep
  their names, flags, and behavior: `ai-nike`, `ai-model`, `ai-load`,
  `ai-forge`, `ai-forge-v`, `ai-makecard`, `ai-innkeeper`, `ai-import`,
  `ai-st`, `ai-kok`, `ai-gpu`, `ai-models`, `ai-stop`.
- No sizing logic is duplicated in the menu. Model rows, contexts, and sizes
  come from the new `ai-load --list-json`; loading always goes through
  `ai-load`, so VRAM preflight, q8 KV, auto-shrink, and death detection apply
  every time.
- Status is **probed, never assumed**. A service is "up" only if its port/API
  answers during this redraw; a model name is shown only if Kobold's API
  reports it. Probe failures render as `?` or `down`, not as a guess.
- ADHD-friendly: one screen, grouped, short labels, one obvious next step,
  no wall of explanation. Detail lives behind a choice, not in the header.
- Nothing destructive gets a casual single keypress. Stop-everything confirms;
  deletes, moves, and renames are not in this menu at all.
- Any eventual replacement of `ai-menu` gets a `.old` backup first, hash
  verification, and sandbox tests before Jimi sees it.

## Header

Redrawn on every return to the menu, from live probes with short timeouts
(about 0.3–0.5 s each, run so a dead service cannot stall the menu):

```text
MITSUMI                                      selekta · RTX 3060
Picked   Rocinante-12B-v1.1.Q5_K_M        24576 ctx · 8.13 GiB
Running  Rocinante-12B-v1.1.Q5_K_M        Kobold up
Services Tavern up · Kokoro up · Innkeeper down
VRAM     10,914 / 12,288 MiB used · 1,374 MiB free
```

Rules:

- **Picked** = `~/.config/ai-model/current`, resolved through
  `ai-load --list-json` so context/size are the loader's own numbers. If the
  state file is empty or stale, say so plainly: `Picked  (none — pick one)`.
- **Running** = what `http://127.0.0.1:5001/api/v1/model` (or `/v1/models`)
  actually reports. If Kobold answers but the name is unreadable:
  `Running  (Kobold up, model unreadable)`. Never claim a loaded context the
  API did not state — the picked row's context is nominal, and `ai-load` may
  have auto-reduced it at load time.
- If picked ≠ running, one amber line says so and names the fix:
  `Picked is not running — 3 loads it.` That is the single next step, not a
  paragraph.
- **Services**: TCP/HTTP probes — Kobold 5001, SillyTavern 8000, Kokoro 8880,
  SillyInnkeeper 48912 (ports from the record; confirm against live scripts
  before building). Ollama 11434 is worth a probe too, since forge work uses
  it and a loaded Ollama model eats VRAM; show it only when up, to keep the
  line short.
- **VRAM**: one `nvidia-smi` query (used/total/free). If `nvidia-smi` fails,
  omit the line rather than printing stale numbers. Optionally name the top
  compute process only when free VRAM is low and Kobold is down — that is the
  WildLifeC case, and naming the hog in the header saves a failed load. This
  reuses the same idea as `ai-load`'s preflight; it does not replace it.
- Long model names: truncate in the middle to fit terminal width, never wrap
  the header into a mess. Respect `COLUMNS`/terminal size; degrade gracefully
  at 80 columns.

## Sections and numbering

Stable numbers matter more than cleverness — muscle memory is the point.
Proposed map (final numbering is Jimi's call; see open choices):

```text
PLAY
  1  Start Mitsumi            ai-nike
  2  Pick a model             filtered picker (below)
  3  Load / switch model      ai-load
  4  Model guide              which model for what, in-terminal

MAKE
  5  Quick card               ai-forge / ai-forge-v (asks quiet or verbose)
  6  Deep card                ai-makecard
  7  Card manager             ai-innkeeper
  8  Train a model            placeholder until the QLoRA flow exists

MODELS
  9  Import loose models      ai-import
 10  Check a model            ai-load --plan on a picked row
 11  Ollama models            ai-models

SYSTEM
 12  Status                   ai-gpu
 13  Services                 Tavern only / Kokoro toggle, as a submenu
 14  Stop everything          ai-stop, with confirmation

  0  Quit
```

Notes:

- The command name in the right column is deliberate: the menu teaches the
  deck instead of hiding it, and anything can still be run directly.
- "Train a model" must not be a fake button. Until the fine-tune flow is real
  (base download outcome, dataset, and target job are all still unknown), it
  either does not appear or prints exactly what is missing. A menu item that
  pretends is worse than no item.
- Services submenu keeps `ai-st` and the `ai-kok` toggle reachable without
  spending top-level numbers. Because `ai-kok` is a toggle that may not verify
  port 8880 (record), the menu should probe 8880 after running it and report
  the probed state, not the script's claim.
- After any action, return to the menu with a fresh header. After a load,
  show the one relevant reminder: set SillyTavern's context to match, and hit
  Connect if Tavern was already open.
- Accept the number, `q`/`0` to quit, and Enter alone to just redraw status.
  Invalid input reprints the menu, never crashes with a traceback.

## Color

Tasteful means mostly **not** colored. Alternating rows exist so the eye can
track a line across the screen, not as decoration.

- ANSI SGR only, no truecolor requirement. Konsole handles 256-color and
  truecolor, but basic/256 SGR survives profile and theme changes better.
- **No background colors.** Konsole transparency and dark themes make
  background striping muddy or unreadable; alternate the foreground instead:
  even rows default foreground, odd rows a muted blue-grey (e.g. 256-color
  103/109 territory) — visible as a rhythm, never as a highlight.
- Accents, sparingly:
  - Header name: bold cyan.
  - Section titles (PLAY/MAKE/…): bold, one muted violet or cyan, same color
    for all four. Rainbow sections are how menus get ugly.
  - Numbers: bold accent; labels stay default/muted. The eye lands on the
    number you type.
  - Command names in the right column: dim.
  - Status: up = green, down = dim grey (down is normal, not an error),
    mismatch/warning = amber. Red only for an actual failure message.
  - Current/running model marker: green `●`; picked-but-not-running: amber `○`.
- Never encode meaning in color alone — `up`/`down`, `●`/`○`, and text labels
  carry it for colorblind and monochrome cases.
- **Off switches, all honored:** `NO_COLOR` set, `TERM=dumb`, stdout not a
  TTY, or a `--plain` flag → zero escape codes, same layout. Piped output must
  stay clean text.
- Readability on dark is the design target (Jimi's Konsole), but nothing may
  rely on a black background: no near-black greys, no dim-on-dim.

## Links vs text

OSC 8 hyperlinks (Ctrl-click in Konsole) only where a click is the natural
next action, and only when the service probed **up**:

| Where | Link target | Visible text |
|---|---|---|
| Header services | `http://127.0.0.1:8000` | `Tavern up` |
| Header services | `http://127.0.0.1:5001` | `Kobold up` |
| Header services | `http://127.0.0.1:48912` | `Innkeeper up` |
| After a load | `http://127.0.0.1:8000` | `Open SillyTavern` |

- Kokoro (8880) is an API, not a place Jimi browses; keep it plain text
  unless a live check shows a useful page there. Do not invent a Kokoro UI.
- A down service is never a link — clicking into a connection-refused page is
  a small betrayal.
- OSC 8 only on a TTY with color enabled; otherwise print the plain URL once
  where it matters (after a load), and nothing extra in the header.
- Menu numbers, model names, and commands stay plain text. Links are for
  leaving the terminal; everything else is typed.

## Tips line

One line under the menu, one tip, chosen by **state first, rotation second**:

- Picked ≠ running → the mismatch fix (already in the header; do not repeat).
- Kobold up → `Tip: SillyTavern context should match the loaded model.`
- Free VRAM low, Kobold down → name the top GPU process.
- Otherwise rotate a short, true list, e.g.:
  - `ai-load --plan <model> shows the math without loading anything.`
  - `Explicit context is never auto-shrunk; the automatic one is.`
  - `Unholy and Tiefighter are 4096-trained Llama-2 — short memory by design.`
  - `4 in the picker filters to RP models.` (only if that binding is real)
  - `After a Kobold restart, Tavern may need Connect again.`

Rules: every tip must be verifiably true of the installed scripts, short
enough for one line, and easy to ignore (dim). No tips about unbuilt features,
no pep talks, no repeating the same tip twice in a row. A `tips off` setting
is cheap to add if they get old.

## Model picker enhancements

The installed `ai-model` already does the hard part right: 60 inode-deduped
text models, real contexts, sizes, current marker. The menu's picker should
be a **view over `ai-load --list-json`**, not a fork of the logic — and
`ai-model` itself stays untouched unless Jimi separately approves changing it.

- **Filter first, list second.** Opening the picker shows categories with
  counts, then a short list — not 60 rows by default:

  ```text
  Pick a model
    1  RP / story            (n)
    2  Chat / companion      (n)
    3  Uncensored instruct   (n)
    4  Thinking / reasoning  (n)
    5  Small / fast          (n)
    6  Card-forge candidates (n)
    7  Other project / llm   (n)
    8  Everything            (60)
    /  Search by name
    0  Back
  ```

- **Tags live in an editable file**, not hardcoded in the menu — e.g.
  `~/.config/ai-model/tags.json`, seeded from `MODEL-GUIDE.md`, keyed by
  relative path, with category + optional one-line note. New downloads show
  up under Everything and an `untagged` count, never silently miscategorized.
  Jimi (or a later pass) can retag without editing code.
- A model may carry more than one tag (Stheno is RP and a forge candidate);
  counts may therefore add up to more than 60, and the screen should not
  pretend otherwise.
- **Row format**, same alternating-color rule as the menu:

  ```text
    3  ● Rocinante-12B-v1.1.Q5_K_M      24576 ctx   8.13 GiB   RP
    4    MN-12B-Mag-Mell-R1.Q4_K_M      32768 ctx   6.96 GiB   RP
  ```

  Number, running/picked marker, name, nominal context, size, short tag.
  One line per model, always.
- **Quant collapsing (optional, Jimi's call):** same model in several quants
  (Castor ×5, Dark Planet ×2, Hivemind 4B ×2, Gemmasutra Mini ×2,
  abliterated Llama-3.1 ×2) can show the recommended 12 GB default with a
  `+4 quants` note, expandable on request. Default view gets shorter;
  nothing is hidden permanently. If collapsing feels like magic, skip it —
  filters alone may be enough.
- **Search:** `/` then a substring, case-insensitive, matches name or tag.
  `qwen`, `12b`, `heretic` should just work.
- **Try-first marker:** a dim `★` on the guide's suggested first pick per
  category, labeled in the guide as suggestion, not ranking. Removable by
  editing the tags file.
- Picking writes the same state file `ai-model` writes (relative path), then
  offers the one next step: `Load it now? [y/N]`. No silent loads.
- Architecture caveat stays visible where it matters: Qwen3.5/Gemma4 support
  in Jimi's KoboldCpp build is **unverified** (record). Until one actually
  loads, those rows can carry a dim `untested arch` note from the tags file,
  removed after the first verified load — honest, and it disappears by itself
  once proven.

## Model guide screen

Menu item 4 prints a **short** in-terminal version of `MODEL-GUIDE.md`: per
category, the try-first pick and one line why, then `full guide:` with the
file path. The terminal version is a cheat sheet, not the whole document —
60 models of prose in a menu is the wall of text this design exists to avoid.

## Implementation shape (for the later build pass)

- One Python 3 script, stdlib only, same house style as the new
  `ai-load`/`ai-model`: env overrides for every path/port/binary so the whole
  thing is sandbox-testable with fakes.
- Probes: `urllib` with short timeouts for Kobold, socket connect for the
  rest, one `nvidia-smi` call. Cache nothing across redraws.
- Dispatch: `subprocess.run` inheriting the terminal, so interactive prompts
  (`ai-load`'s y/N switch, `ai-makecard`'s own menu) work untouched.
- Tests before delivery, per the smoketest rule: fake services up/down,
  picked≠running, stale state file, `NO_COLOR`, non-TTY (assert zero escape
  bytes), 80-column rendering, filter/search/tag parsing, untagged models,
  invalid input, and a dispatch test proving each number runs the right
  command with no arguments invented.
- `ai-gui` mirroring is a separate, later decision. Terminal first; if the
  GUI survives at all, it should read the same tags file and `--list-json`.

## Live files that must be read from selekta before building

Do not assume any of these from scratch copies or memory — December changed
several scripts, and workspace scratch is known to diverge from live:

1. `ls -l /home/tsumi/.local/bin/ai-*` — what actually exists and is executable.
2. `/home/tsumi/.local/bin/ai-menu` — current numbering and labels.
3. `/home/tsumi/.local/bin/ai-gui` — whether the fixed picker ever landed.
4. `/home/tsumi/.local/bin/ai-nike` — what the full stack really starts, in
   what order, and whether it hands loading to `ai-load`.
5. `/home/tsumi/.local/bin/ai-stop`, `ai-st`, `ai-kok`, `ai-gpu`, `ai-models`
   — exact behavior, ports, and whether `ai-kok` is still a blind toggle.
6. `/home/tsumi/.local/bin/ai-forge`, `ai-forge-v`, `ai-makecard`,
   `ai-innkeeper`, `ai-import`, and `ai-conf` if present — entry points and
   any prompts the menu must not swallow.
7. `~/.config/ai-model/current` and any registry/config `ai-conf` uses —
   state the menu must agree with.
8. KoboldCpp version (`/home/tsumi/koboldcpp --version` or equivalent) — bears
   on the Qwen3.5/Gemma4 `untested arch` note.
9. Terminal facts: `echo $TERM`, whether `NO_COLOR` is set, typical Konsole
   width. (Konsole profile colors only if the palette looks wrong live.)

One read-only paste can collect 1–7; nothing in that list writes anything.

## Open choices for Jimi (max 3, for later — not blocking this prep)

1. **Numbering:** adopt the new grouped numbers above, or keep the old 1–12
   muscle memory and only add header/color/guide around it?
2. **Picker default:** category filters first, or the full 60 alphabetical
   (current `ai-model` behavior) with filters one keypress away? And should
   multi-quant models collapse to the recommended quant?
3. **GUI:** mirror the new menu in `ai-gui`, or let the terminal menu be the
   one true deck and retire the GUI?
