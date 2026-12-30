# MiTSUMi deck v3 (ai-menu)

Grows menu-v2 on selekta. Same warez/BBS .nfo skin, exact block MiTSUMi
banner and palette (bright cyan face, magenta shadow/accents, grey
secondary, foreground only), live-probed header, category model picker
via `ai-load --list-json` + editable `~/.config/ai-model/tags.json`.
`ai-nike` command name unchanged. Plain/`NO_COLOR`/non-tty fallback is
pure ASCII with the same layout. Numbers are stable within v3 (no
conditional renumbering; `d` is display/output); `b`/`q`/`0` go back, Enter is always the safe
answer, EOF/Ctrl-C exit clean.

## Layout

Main menu stays lean; extras live in submenus.

- PLAY: 1 Start MiTSUMi (`ai-nike`), 2 Bedtime (`ai-bedtime`, its own
  menu), 3 Pick a Model, 4 Load / Switch Model, 5 Model Guide
- MAKE: 6 Quick Card, 7 Deep Card, 8 Card Manager, g Prompt
  (`ai-prompt`; says plainly with the fix if it is not installed yet),
  9 Fine-Tune (status only — see below)
- MODELS: 10 Import Loose Models, 11 Check a Model, 12 Ollama Models,
  13 Model Tools > (Disk Hogs, Duplicate Models, Benchmark Loaded Model)
- MACHINE: 14 Doctor, 15 Machine > (Sound, Bluetooth + Mic, GPU, UPS,
  Displays, Night Mode, Desktop Rescue, Don't Sleep, Network,
  Speed Test + Egress, Disk Health)
- SYSTEM: 16 Status (`ai-gpu`), 17 Services, 18 System Tools > (Port Map,
  Updates, Snapshot / Rollback, Logs, What Crashed, Containers),
  19 Backup My Scripts, 20 Stop Everything

Labels are Title Case per word (small words a/an/the/and/or/of/to/for/
in/on/with stay lowercase). Keys are bright magenta; capital letters in
labels pop one shade brighter than the rest of the row. Plain/`NO_COLOR`/
non-tty output has no escapes at all. Numbers 1-20 never move; `g` is
the one letter row, and the palette finds Prompt by search too.

## Display and output (press `d`)

Two saved choices in `~/.config/ai-model/display.json`, nothing more:

- Display **Auto** (default) / **Full** / **Classic**. Auto and Full draw
  navigation as one fitted alternate-screen frame sized from the
  terminal's actual rows/columns — not pixels, and no claim to know
  whether Konsole itself is OS-fullscreen. Auto gives a big window
  (100+ columns, 36+ rows) the full deck and a smaller one the compact
  deck; Full always uses the fitted presentation; Classic is the
  original scrolling menu. Fitted frames are exactly the terminal's row
  count with the prompt on the last row, reserved status/warning/footer
  slots (no jumping), no line wide enough to wrap, and SIGWINCH redraws
  immediately at the new size, preserving typed input and reusing cached
  status instead of re-probing. Layout: colour fitted screens at 112+
  columns get a centred graffiti hero logo (original half-block
  letterforms drawn at run time, sized by rows and columns, dotted
  lowercase i's) over coherent panels; smaller screens keep the classic
  block banner, compact columns, or internal paging
  (`n`/`p`) with stable numbers. Submenus, services, and the model
  picker fit and page the same way, page size from rows. Action output
  always leaves the alternate screen, so it stays in normal scrollback.
- Output **Auto** (default) / **Pop-out** / **Inline**. Auto pops out
  only in fitted tty use with a graphical session and a supported
  terminal (Konsole first, `konsole --separate -e ...`, argv list, no
  shell; alacritty/xterm if present); Classic/plain/non-tty/missing
  terminal stay inline. Explicit Pop-out also works from Classic.
  Pop-out screens: Doctor, model guide, displays, network, disk hogs,
  duplicate models, port map, updates, logs, what crashed, and the long
  model picker (child returns only the choice through a private 0700
  temp dir; parent then writes state/offers load exactly as inline).
  Reports use normal terminal scrollback; `q`/Enter closes. Doctor is
  also saved to `~/.config/ai-model/last-doctor.txt` (path shown), so
  closing never loses it. Cancel, closing the window, crash, or timeout
  means no selection; a terminal that fails before the child starts
  falls back inline once. Children never pop out again. Wayland may
  ignore geometry, so none is requested — the child adapts to the
  rows/columns it gets.

Always inline: sudo prompts, every confirm, bedtime and all external
`ai-*` programs, quick card, import, services, stop everything, backup,
benchmark, speed test, sound/Bluetooth/GPU/UPS/night/desktop-rescue/
don't-sleep/disk-health actions, and snapshots/containers (they contain
pin/prune confirms).

One-run overrides: `--auto|--full|--classic`,
`--popout|--inline|--output-auto`, plus `--plain`/`--no-banner`.
Overrides never rewrite the saved preference. `--plain`, `NO_COLOR`,
`TERM=dumb`, and non-tty are always classic readable output with no
alternate screen.

## Rules every util follows

Read actual state first; fast timeouts; missing tools print `n/a`;
destructive/state-changing actions confirm with Enter = no; no silent
kills, switches, or deletes; results are probed/read back and reported
as they actually are, never claimed.

Highlights: Doctor is one plain pasteable read-only screen (services
5001/8000/8880/11434/48912, VRAM + hogs, disk, GPU temp/cap, UPS,
timezone, default sink + mute, loaded model). Sound reads the real
PipeWire default sink before prescribing (muted Bluetooth at 28% was
the Dec 11 fault); EasyEffects is never killed. GPU: free the card
(confirm per PID, TERM, KILL only on a second confirm) and volatile
power cap 130/160/other via sudo. Kokoro is started/stopped with
directed `podman` commands, not the blind `ai-kok` toggle, and Stop
everything probes after `ai-stop` (whose docker-vs-podman bug can leave
Kokoro up) and offers the podman fix. Disk hogs and duplicate models
are report-only; model prune stays parked. Backup writes a dated
tarball of `~/.local/bin/ai-*` + ai configs to `~/ai/backups/`,
excluding secret-looking files and never `~/.ssh`. Benchmarks log to
`~/.config/ai-model/benchmarks.log` (one short generation, confirm
first). Don't sleep blocks sleep only, not idle, so screens can still
go dark; state in `~/.config/ai-model/inhibit.pid`, off actually
releases it. Night mode records prior brightness in
`~/.config/ai-model/night-mode.json` and undo restores it. Egress is
report-only — California VPN egress is wanted, never "fixed".

## Honest omissions

- Fine-tune: no one-tap launcher. Base is
  huihui-ai/Llama-3.2-3B-Instruct-abliterated in the Unsloth Podman
  image, but no dataset/target has been stated, so the deck shows
  status only and invents no training run.
- Updates: check/report only. Applying (`ujust update` /
  `rpm-ostree upgrade` + reboot) is left to a watched terminal.
- Rollback: deployments listed and the booted one can be pinned on
  confirm; rollback itself is left out for the same reason.
- Do Not Disturb: no clean KDE command-line switch found, so config
  files are not hacked. Night mode dims only if `kscreen-doctor`
  actually reports brightness; otherwise it changes nothing.
- Speed test: `speedtest-cli` if present, else a bounded one-connection
  curl test labelled approximate.
- Ollama service: no known launcher script, so only model unload is
  offered. Image prune is left out; container volumes are never touched.

## Install / test

`./install.sh` — backs up an existing `~/.local/bin/ai-menu` to
`ai-menu.old` first; `tags.json`/`MODEL-GUIDE.md` install only when
missing, so edits are never clobbered.

`python3 test-ai-menu.py` — fully mocked (fake ai-* commands, services,
nvidia-smi, pactl/wpctl, upsc, kscreen-doctor, ss, journalctl,
timedatectl, systemd-inhibit, bluetoothctl, rpm-ostree, podman,
smartctl, curl, sudo, Kobold HTTP, filesystem fixtures, PTY sizes/
SIGWINCH, fake Konsole). No live actions, no real network.

## Everything deck (keys, main numbers unchanged)

- `m` Modes: Play, Bedtime, Forge, Game, Work, Blackout. Actual state and
  exact plan/no-ops/warnings first; one mode confirm plus separate sudo,
  per-PID, or destructive confirms where needed; partial failure is named.
  `modes.json` is a whitelist only and cannot name commands. Blackout is
  kscreen brightness only (default 0, undo saved); no fake DND/DPMS.
- `/` palette (`/sound`, `/doctor`, model names), favorites/recents, `*n`
  favorite. Typed text is search only, never a shell command.
- `c` Continue: last action/model/mode/profile, latest bedtime metadata
  (never story text), latest card. Stale items run nothing.
- Wide fitted screens (150+ columns, 35+ rows) get the hero logo over a
  tall menu column beside a full-height live cockpit (UPS values wrap,
  never ellipsise; deck-keys panel when height allows), refreshed every
  10 seconds without losing typed input. Attract mode uses the big logo
  when it fits. Plain/NO_COLOR/non-tty keep the classic ASCII banner.
- `f` Doctor fix: pasteable report saved first, then only safe evidenced
  repairs, one confirm and re-probe at a time.
- `e` Extras: profiles (MiTSUMi/Wren/June/Stheno/custom; only MiTSUMi's
  known af_heart seeded, SillyTavern character/voice not faked), model
  memory, Hugging Face download queue, phone remote, black box/undo,
  restore points, attract and idle setting, display, help.
- Downloads use installed `hf` argv only, no token handling, detached
  queue, stop/resume-by-restart (no pause claim), size/sha256 verification,
  ai-import only on confirmation. Kokoro/voice and Whisper .bin traps refuse.
- Phone remote is opt-in plain HTTP on the LAN with a random per-run token
  and explicit POST confirms. It is deliberately limited: status,
  keep-awake and safe non-interactive service actions; modes, interactive
  launchers and Bedtime stay on the desktop. Never port-forward it.
- Black box is private, bounded and redacted; undo only safe recorded
  actions with prior state. Restore points exclude secrets/models/caches,
  verify manifests/hashes, preview and pre-back up before restoring.
- `a` attract mode; idle attract defaults off. `h` help, `d` display.

AiDot is not included. Model prune remains parked. Fine-tune remains
status-only, updates check-only, and rollback apply remains left out.
