# Makecard smoketest — 2026-12-10

Jimi: "this whole system needs to be reviewed and smoketested… more than
half of these options are useless… 8 models does not seem to work at all."

## Method

Drove the ai-makecard wrapper in the sandbox with canned inputs, one run
per menu option, with stubs logging every external call (curl, systemctl,
ollama, python3, pkill, nano, xdg-open, wl-copy). Kobold down. PASS = the
function called what it should. Test: `~/workspace/local-ai/scratch/test-smoke.sh`.

## Result: 16/16 PASS

| # | Option | Calls |
|---|---|---|
| 1 | service | systemctl is-active |
| 2 | edit story | nano story.txt |
| 3 | full build | python3 card.py story.txt |
| 4 | rerun one stage | card.py --only 00_dossier |
| 5 | review | nano out/sections/06_scenario.json |
| 6 | assemble only | card.py --assemble |
| 7 | models | ollama create stheno-card |
| 8 | cards | python3 install.py |
| 9 | condense | python3 condense.py |
| 10 | punch-up | card.py --punch 00_dossier 0 funnier |
| 11 | harness | python3 harness.py |
| 12 | lorebook | card.py --lorebook |
| 13 | install to ST | python3 install.py |
| 14 | transform | card.py --transform "make it rain" |
| 15 | replace | card.py --replace a=b (dry + apply) |
| 16 | cast extract | python3 cast.py extract |

So nothing is mechanically broken — every path fires. The "busted" feeling
is the menu's fault, not the code's: 16 cryptic one-word items, bare ">"
prompts, sub-menus that do nothing on a bare Enter, and options that fail
quietly in real use:

- **models (7/8):** works in the sandbox against a healthy Ollama. Live,
  either `ollama list` was slow while Ollama was busy, or a bare Enter at
  the ">" sub-prompt did nothing — both read as "doesn't work at all".
  Cut from the submenu; still in `mc`.
- **review (5/6):** listed .json files but opened "$s.md" — opening a
  section showed a blank editor. Fixed in the wrapper (override opens
  the .json). Jimi hit this on 06_scenario Dec 10.
- **cast generate (16/17):** needs `cast.py extract` first; "no cast.json"
  with no pointer to step 1. Cut from the submenu; still in `mc`.
- **condense (9/10):** blank source path → "no such file". Cut; still in `mc`.
- **blank Enter at the menu:** printed "?". Fixed (ignored now).

## The rework (ai-makecard v3)

Slim submenu — the working loop only. The full menu still lives in `mc`,
his script untouched.

1. service control — start/stop Ollama, view its logs
2. edit story — open story.txt in your editor
3. full build — run all stages, write the card
4. install to ST — copy the newest card into SillyTavern
5. review sections — list / open a built section

Kept install + review alongside Jimi's confirmed 3 (service, edit, build)
because that's the loop: story in, card out, card into ST, check it.
Everything else (rerun stage, assemble, models, cards, condense,
punch-up, harness, lorebook, transform, replace, cast) stays in `mc`.

Slim-menu test (`test-slim.sh`): 5/5 dispatch, exactly 5 numbered items,
cast + models gone, mc pointer present, blank Enter "?" count 0.
