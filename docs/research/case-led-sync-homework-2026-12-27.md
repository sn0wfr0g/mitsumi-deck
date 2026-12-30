# Case LED Sync Homework — selekta + K740 + AiDot A1

Date: 2026-12-27 (overnight research only — no builds, installs, purchases, or changes to selekta)
Status: homework. Nothing here is a build go. Persistent daemon / typing-reactive effects remain backburnered until Jimi lifts that.

## Executive verdict

**Yes, plausibly — with one cheap read-only check deciding most of it.**

- **Keyboard (K740): solved already.** ai-kbd's volatile per-key direct stream works live at ~20fps on a 20×6 grid. It stays the canvas. Brick-proof rule stands: volatile stream only, no config/keybind/reset/firmware writes.
- **Motherboard (ASUS ROG Strix Z390-E): likely controllable over USB HID, not SMBus.** Boards of this generation expose an internal "AURA LED Controller" USB device (commonly `0b05:1872`, "Addressable Gen 2" — mid-cycle X470/Z390). If `lsusb` on selekta shows that, OpenRGB can probably drive the onboard I/O-shroud zone + the 2× 12V RGB headers + 1× 5V ARGB header with no kernel patch. A Z390-E owner reports OpenRGB finds and controls the board's LEDs without Armoury Crate (forum report, Windows context — inference for Linux, not proof).
- **RAM (G.Skill Trident Z 4×16GB): supported family, but SMBus-gated.** OpenRGB lists G.Skill Trident Z RGB/Neo/Royal under ASUS-Aura-based RAM. On Linux that needs `i2c-dev` + Intel `i2c-i801`, user access to `/dev/i2c-*`, and care: SMBus probing is the one genuinely risky part of this whole project. Bazzite ships OpenRGB-related i2c drivers (i2c-piix4, i2c-nct6775) in-image, which helps.
- **AIO: unknown until identified.** Model/control path in selekta is not in the record. If its lighting plugs into the board's ARGB/RGB header, it syncs for free with the motherboard. If it's USB (Corsair/NZXT/ASUS Ryujin class), OpenRGB or liquidctl may cover it. If it's Molex/button-only, it's a dumb rainbow and stays out of the sync cast. Do not conflate with the Windows box's Corsair Link-era AIO.
- **Bulb (AiDot A19 A1): room accent only.** ai-lights already controls it; LAN latency/rate limits make it a slow color wash, never a frame-synced device. Dec 27 status test result is unreported — confirm it's reachable before designing around it.
- **Focus-drift guard: feasible with local-only sensing.** KWin script → D-Bus for active app category, Wayland idle protocol / ScreenSaver D-Bus for idle, evdev timestamps-only for typing cadence (privacy caveats below), Android geofences for coarse zones. Escalation via keyboard edges → bulb → voice/text fits ai-focus's existing stuck/switch/pause design.

**Smallest proof, when Jimi says go:** `lsusb` (read-only) → if `0b05:1872` present, try OpenRGB AppImage/Flatpak `--list-devices` → one static color on the motherboard zone → then RAM via SMBus → then conductor. Each step reversible, none touches firmware.

---

## 1. Known facts (record) vs inference vs unknown

### Record
- Selekta: Bazzite Linux, i9-9900K, ASUS ROG Strix Z390-E, 64GB G.Skill Trident Z 4×16GB (moved in Oct 8, 2026), RTX 3060 12GB, Corsair CX850M PSU (dark, no RGB). RGB Corsair CX650F remains in the old Windows machine — not selekta hardware.
- LED cast per Jimi, Dec 27: motherboard, RAM, AIO. Front radiator, tubes at top, pump LED can go red; Dec 26 air purge left it upright/silent/28°C.
- Keyboard: Redragon Dharma 98 K740BG-RGB, USB `258a:010c` BY Tech; ai-kbd volatile direct stream live, 20×6 slot grid, 42 effects, deck `k` confirmed Dec 22. OpenRGB does **not** support `258a:010c` — ai-kbd remains the only driver, which is fine.
- Bulb: AiDot A19 "A1" via ai-lights; Dec 27 Jimi said powered/on house Wi-Fi/same network; status result unreported.
- ai-focus Phase 1 built/tested, not uploaded/installed: 50-min blocks, 10-min spoken check-ins, stuck/switch/pause, no screen watching.
- Jimi bought individually addressable LED strips at some point (Dec 20 mention); model/controller/location unknown. Not reopened here — noted only as a possible future ARGB-header load if they surface.

### Inference (labeled)
- Z390-E Aura controller is probably the USB HID variant (`0b05:1872` class), based on generation peers (Z370-E/X470 boards show that ID) and protocol write-ups placing `1872` at mid-cycle Z390. **Unverified on selekta until `lsusb`.**
- Trident Z sticks are probably the ENE-controller RGB variant OpenRGB supports; exact submodel/part number unknown, and non-RGB Trident Z exists — but Jimi lists RAM in the LED cast, so RGB variant is a safe working inference, still to confirm by label photo.

### Unknown
- AIO model, pump/fan lighting wiring, whether anything is plugged into the board's RGB/ARGB headers right now.
- Whether Bazzite image on selekta already loads i2c modules / grants `/dev/i2c-*` access.
- Bulb LAN reachability right now (AP isolation was a suspect Dec 27).
- Exact RAM part number; whether sticks currently light up / what pattern.

---

## 2. Motherboard: ASUS ROG Strix Z390-E

### Headers and zones (ASUS official)
From ASUS's product page for the ROG Strix Z390-E Gaming (https://rog.asus.com/us/motherboards/rog-strix/rog-strix-z390-e-gaming-model/):
- **2× AURA RGB headers** (4-pin, 12V/G/R/B): 5050 strips, max 3A @ 12V, ≤3m.
- **1× AURA Addressable header** (3-pin, 5V/Data/Ground): WS2812B, max 3A @ 5V, **max 60 LEDs** per ASUS spec footnote.
- Onboard illumination: ROG logo + I/O shroud "cyber-text" lighting — effectively one onboard zone (reviewers describe a single onboard RGB zone in the rear I/O cover; https://www.kitguru.net/components/motherboard/ryan-martin/asus-rog-strix-z390-e-gaming-motherboard-review/3/).
- Manual (E14841, Sep 2018) names them `RGB_HEADER1-2` plus the addressable header, and warns: power off / unplug ATX before installing or removing components on these headers (manual PDF via https://data2.manualslib.com/cpdf/31/153/15224/d3850e.pdf).

**Voltage warning that matters:** 12V 4-pin and 5V 3-pin ARGB are different headers with different pinouts. Plugging a 5V ARGB device into 12V (or forcing connectors) can kill LEDs. The ARGB header is the white 3-pin with a missing-pin gap; the 12V headers are 4-pin. Never adapt between them without a proper converter.

### Controller / protocol
ASUS Aura motherboards come in two families in OpenRGB:
- **SMBus variants** (older: Z270/Z370-era and AMD X370/X470 etc.) — RGB controller on a secondary SMBus behind the Super I/O; on Linux historically needed a kernel patch for `i2c-nct6775` secondary bus access.
- **USB variants** — internal USB HID "AURA LED Controller," 65-byte HID reports (report ID 0xEC), runtime topology discovery: firmware + config table tell the driver how many fixed LEDs and ARGB headers exist. Direct per-LED control packet exists (0x40 class).

OpenRGB's wiki supported list (https://openrgb-wiki.readthedocs.io/en/latest/Supported-Devices/) lists ASUS Aura SMBus boards including ROG Strix Z370-E and Z490-E, and "ASUS Aura (USB Variants) / ASUS Aura Addressable Headers" — **Z390-E is not explicitly named** on that page. The wiki itself notes unlisted ≠ unsupported, just untested. Separately, a Z390-E owner on the ROG forum reports OpenRGB successfully finds the motherboard and controls its LEDs without Armoury Crate (https://rog-forum.asus.com/t5/armoury-crate/armoury-crate-v4-1-6-0-report-here-if-any-issues/m-p/867428) — that's a Windows/portable context, so treat Linux success as inference.

Protocol references placing `0b05:1872` as "Addressable Gen 2 — mid-cycle X470/Z390": https://github.com/hyperb1iss/hypercolor/blob/HEAD/docs/specs/24-asus-aura-protocol-driver.md and a small Linux Aura tool noting `1872` among same-protocol mainboard controllers (untested there): https://github.com/Sys64k/caselight. Linux hardware probes show `0b05:1872 AURA LED Controller` on Z370-E/X470-class boards (https://linux-hardware.org/?id=usb:0b05-1872&page=1).

**What this means practically:**
- If selekta's `lsusb` shows `0b05:1872` (or another `0b05:18xx` Aura ID): motherboard lighting is a USB HID device. No SMBus, no kernel patch, no Secure Boot problem. OpenRGB (or a tiny direct HID driver in ai-kbd style) can set zones; Direct mode likely available for per-LED ARGB header streaming.
- If no Aura USB device appears: fall back to SMBus path — Bazzite shipping `i2c-nct6775` drivers (per Bazzite README, https://github.com/ublue-os/bazzite) may already cover the secondary bus; still needs `/dev/i2c-*` permissions and the SMBus caution in §7.
- Zone/LED counts are discovered at runtime from the config table; don't hardcode. Expect roughly: onboard zone (few LEDs), RGB header 1, RGB header 2 (each single-color zones), ARGB header (resizable zone, set LED count to what's actually plugged in, ≤60).

### Known issues
- Armoury Crate/Aura on Windows famously loses this board; irrelevant on Bazzite except: if the board's Aura controller was left in a weird state by Windows software, a full power drain (PSU off, wait, boot) resets RGB to defaults per forum reports. Only if needed.
- BIOS has Aura on/off + standby lighting settings; if zones are dark in OpenRGB, check BIOS Aura setting before blaming drivers. (Inference from ASUS board conventions; verify in BIOS only if symptom appears.)

---

## 3. RAM: G.Skill Trident Z (exact submodel unknown)

### Support
OpenRGB wiki lists under "ASUS Aura Based" RAM: **G.Skill Trident Z RGB, Trident Z Neo, Trident Z Royal** (https://openrgb-wiki.readthedocs.io/en/latest/Supported-Devices/). These use ENE RGB controllers spoken to over SMBus. Each stick is its own device/zone; Trident Z RGB typically exposes a small LED count per stick (light bar segments) — exact count discovered at detection.

### Linux/Bazzite requirements
- Kernel: `i2c-dev` + Intel chipset driver `i2c-i801` (OpenRGB wiki SMBus section: https://openrgb-wiki.readthedocs.io/en/latest/). RAM lives on the primary chipset SMBus, so unlike old ASUS motherboard controllers, **no kernel patch** should be needed for RAM.
- Permissions: user access to the relevant `/dev/i2c-*` node. Options, safest first: udev rule granting the seated user / a dedicated group access to that specific bus; group membership (`i2c` group where it exists); **not** `chmod 777` as a permanent state (wiki suggests it as a quick test; treat as test-only).
- Secure Boot: loading signed in-tree modules (`i2c-dev`, `i2c-i801`) is fine under Secure Boot. Custom/patched kernels or unsigned out-of-tree modules are where Secure Boot bites — another reason to prefer the USB path for the motherboard and stock modules for RAM.
- Bazzite specifics: image-based/immutable. Bazzite docs say package layering via `rpm-ostree` is a last resort — layered packages can pause updates on dependency conflicts and need a reboot (https://docs.bazzite.gg/Installing_and_Managing_Software/rpm-ostree/). Bazzite already includes OpenRGB-related i2c drivers in-image (i2c-piix4, i2c-nct6775) per its README. Install options ranked for this use:
  1. **AppImage** (official OpenRGB Linux build) — no system change, easy delete; needs udev rules installed manually for USB access; full host device access for SMBus.
  2. **Flatpak** (`org.openrgb.OpenRGB`, official, maintained by OpenRGB devs) — clean updates, `devices=all` in manifest, but sandboxing can block restricted transports: the Flathub notes explicitly warn some devices (NVMe, Super I/O class) may not be controllable from Flatpak and recommend AppImage/distro package instead (https://github.com/flathub/org.openrgb.OpenRGB). SMBus RAM is exactly the kind of thing that may or may not survive the sandbox — test, don't assume.
  3. **Fedora package layered** (`openrgb` exists in Fedora repos with `openrgb-udev-rules`; https://packages.fedoraproject.org/pkgs/openrgb/openrgb/) — best integration/udev, but rpm-ostree layering cost above. Fedora's build may lag upstream (1.0rc2-era snapshot in Fedora 43/44 at research time).
  4. **Distrobox** — fine for CLI experiments, awkward for udev/systemd integration and device permissions; not recommended as the conductor's home.
- udev rules: from OpenRGB 1.0, rules are generated by OpenRGB itself (`--print-udev-rules` / https://openrgb.org/udev per Flathub notes); distro packages install them automatically. On immutable Bazzite, `/etc/udev/rules.d/` is writable and persists.

### Risks specific to SMBus/RAM
- OpenRGB's own warning: reverse-engineered protocols, direct hardware access; two historical hardware-damage instances (MSI Mystic Light bricking — code disabled; Gigabyte Aorus Z390 boards bricked by dumping SMBus address 0x68 during reverse engineering — SMBus Tools page hidden by default now) (https://openrgb-wiki.readthedocs.io/en/latest/).
- Translation for selekta: **never run blind SMBus scans/dumps** (`i2cdetect -y` probing every address, `i2cdump`) as a casual diagnostic. Listing adapters (`i2cdetect -l`) is safe. Let OpenRGB's known-device detection do the talking, one app at a time on the bus (SMBus has no arbitration between competing RGB apps; on Bazzite nothing else should be poking it).
- ENE RAM controllers can get into a non-detecting state (known OpenRGB FAQ issue class for ENE-based modules); a full power drain usually resets. Note it, don't preemptively fiddle.

---

## 4. AIO: possibilities by control path (model unknown — do not guess)

| Control path | How to recognize | Sync verdict |
|---|---|---|
| Lighting cable → board 5V ARGB header (3-pin) | Thin 3-pin cable from pump/fans to white header near SATA/CPU fan area | **Best case.** Syncs as part of motherboard ARGB zone via OpenRGB USB path. LED count set manually. |
| Lighting cable → board 12V RGB header (4-pin) | 4-pin cable to RGB_HEADER1/2 | Syncs as single-color zone. Fine for washes/pulses, no per-LED. |
| USB cable pump → internal USB 2.0 header | Micro-USB/mini-USB on pump block, cable to mid-board USB header; shows in `lsusb` (Corsair 1b1c, NZXT 1e71, ASUS 0b05…) | Likely covered: OpenRGB lists Corsair Hydro/H100i PRO, NZXT Kraken Xx2/Xx3, ASUS Ryuo-class; liquidctl covers many Corsair/NZXT/ASUS Ryujin models exactly (https://github.com/liquidctl/liquidctl). Exact model decides. |
| SATA/Molex power + button/remote hub | Power-only cable, inline controller, RF remote, case LED button cycles modes | **Dumb.** No software sync without replacing controller. Set a tasteful static mode and exclude from cast. |
| Pump LED only, powered by pump header/Molex, red = alarm | No lighting cable at all; LED color tied to pump state | **Do not touch.** That red is a warning light (see §7). Leave it honest. |

Evidence to collect later (photos, no disassembly beyond side panel):
- Pump block top/side: logo, model text, ports (USB? 3-pin? 4-pin?).
- Every cable leaving pump + radiator fans, traced to where it lands (header names silkscreened on board).
- Radiator size/fan count, fan frame labels.
- `lsusb` output — a cooler USB ID identifies the family instantly.

OpenRGB cooler support classes (wiki): AMD Wraith Prism, Corsair Hydro series, NZXT Kraken Xx2/Xx3; newer lists add more (ASUS Ryuo, Corsair Commander ecosystem, etc. — check exact model in the version's device list, e.g. openrgb.org devices page for that release). liquidctl is the alternative/complement for USB AIOs and also handles pump/fan speeds — but **lighting sync should not casually share a tool with pump control**; if liquidctl ever enters, lighting-only commands, pump curves untouched unless Jimi explicitly asks.

---

## 5. Sync architecture (design only)

### Conductor model
One small user-space conductor process (future `ai-lights`-family tool, systemd **user** service later — design only, backburnered daemon rule respected) renders a shared effect state and fans out to four sinks at different rates:

| Sink | Transport | Rate | Role |
|---|---|---|---|
| K740 keyboard | ai-kbd volatile stream | ~20 fps | Canvas: sprites, text, ripples |
| Motherboard zones + ARGB header | OpenRGB SDK (TCP 6742, localhost) or direct HID | 10–20 fps ARGB; 5–10 fps single-color zones | Case frame / ambient |
| RAM sticks | OpenRGB SDK (SMBus behind it) | 5–10 fps | Vertical bars, gradients |
| AiDot bulb A1 | ai-lights LAN | ≤1 update / 1–2 s, color-change only | Room wash |

OpenRGB provides a network SDK (default port 6742) designed for third-party effect engines, with per-device/zone LED updates and Direct mode semantics: individual LEDs, no fade/flicker, not saved to device memory, made for rapid software-driven effects (https://openrgb.org/sdk.html; protocol doc mirrored at https://git.shieldus.co.za/root/openrgb/-/blob/main/Documentation/OpenRGBSDK.md). Python clients exist (openrgb-python). Direct mode availability is per-controller; check the device's mode list at detection time.

Why SDK over CLI: CLI is for static sets/profiles; per-frame animation needs the SDK socket. Why not direct libraries for everything: OpenRGB already solved Aura USB + ENE RAM; ai-kbd already solved the keyboard; ai-lights solved the bulb. Conductor glues, doesn't reimplement drivers. Exception: if OpenRGB's Aura USB handling misbehaves on this board, a tiny direct HID driver (65-byte reports, config-table discovery) is a known-quantity fallback — later, only if needed.

### Timing & failure isolation
- Single monotonic clock; each sink has its own frame budget and **drop-frame, never queue** policy. Keyboard is master visual; case/RAM sample the same effect function at their rate; bulb gets the effect's dominant color, smoothed.
- Each sink in its own thread/task with timeouts. Bulb offline (AP isolation, house Wi-Fi weirdness) must never stall keyboard frames. OpenRGB server death → case/RAM freeze at last color or revert; conductor keeps keyboard+bulb running and logs.
- Revert-to-safe: on conductor exit/crash, keyboard stream stops → firmware reverts on its own (~1s, per ai-kbd design). Case/RAM: send one final "calm static" frame (dim warm white or off, Jimi's choice) on clean exit; on crash they hold last frame — acceptable, and a watchdog in the systemd unit can restart into calm mode. Bulb: leave as-is or restore previous color if ai-lights recorded it.
- No firmware/config writes anywhere: keyboard volatile-only (standing rule), OpenRGB Direct mode doesn't save to device memory, no Aura "commit" of hardware modes unless Jimi explicitly wants a persistent static look.
- Brightness caps per sink (bulb especially at night), global dimmer, and a hard "blackout" shortcut.

### Typing-reactive input (future, backburnered)
evdev timestamps only — count key-down events in a sliding window, discard codes immediately, never log. See privacy notes §6. Ripples/speed effects consume cadence, not content.

---

## 6. Effect designs mapped across devices

Device shorthand: **KB** keyboard 20×6 · **MB** onboard zone · **ARGB** header load (AIO fans/strip if present) · **RGB12** 12V zones · **RAM** 4 sticks · **BULB** room wash.

- **Nyan Cat** — KB: pink Pop-Tart cat sprite bobbing right side, rainbow trail streaming left, starfield. RAM: rainbow gradient bars chasing upward. ARGB: rainbow wave. MB/RGB12: slow hue cycle. BULB: pastel pink/blue alternating every few seconds. Typing faster = cat flies faster, trail denser.
- **Knight Rider / KITT** — KB: red scanner eye sweeping with fading trail on black. RAM: red pulse traveling stick to stick in sync with sweep direction. ARGB/MB: dim red breathing. BULB: very low red pulse (or off — room stays dark, scanner pops). Typing = sweep speed / Turbo Boost.
- **Koi pond** — KB: deep blue-green water, 2–3 orange/white koi drifting (blob sprites), typing spawns ripples koi flee. RAM: teal gradient, slow. ARGB: water shimmer. BULB: dim aqua wash.
- **Nebula** — KB: purple/pink gas clouds (value-noise), twinkling stars. RAM: magenta→violet gradient. MB/ARGB: deep purple slow swirl. BULB: faint violet.
- **Crystal growth** — KB: frost fractals creep from corners, melt, regrow differently (random seed each cycle). RAM: ice blue-white sparkle. ARGB: pale cyan. BULB: cool white, low.
- **Focus-drift ambient states** — On-quest: calm teal/green edges, everything else dim/off. Drift-1 (~5 min): KB edges amber slow pulse. Drift-2 (~10 min): bulb warms, KB spells BACK?, RAM amber. Drift-3 (~20 min): voice/text check-in (break/switch/stuck), lights hold amber until answered. Break: soft blue breathing with countdown drain on RAM bars. Done: brief green sweep + "day is counted" state. Play/tinkering: guard fully off (anti-twirl rule).

---

## 7. Focus-drift sensing on KDE/Bazzite

- **Active app/window category:** Wayland deliberately blocks global window snooping; on KDE the sanctioned path is a tiny **KWin script** listening to `workspace.windowActivated`, reading `resourceClass` (app id) — and *not* caption/title by default — then `callDBus` to the guard daemon (KWin scripting API: https://develop-kde-org.melissaautumn.com/docs/plasma/kwin/api/ — mirror of KDE docs; API as of KWin 6.0). Category mapping is a local allowlist per quest (e.g. job hunt: browser job sites + mail + docs = on-task; but browser is also YouTube — category by app alone is coarse. Optional, opt-in refinement: title *keyword* matching done inside the KWin script, sending only the resulting category, never the title. Default off.)
- **Idle:** Wayland `ext-idle-notify-v1` via compositor, or D-Bus `org.freedesktop.ScreenSaver` signals (ActiveChanged / idle time where exposed). KDE Wayland: compositor idle protocol is the reliable source; ScreenSaver D-Bus covers lock state. X11 fallback (EWMH + MIT-SCREEN-SAVER) only if session is X11 — check `$XDG_SESSION_TYPE` at setup.
- **Typing cadence:** evdev on the K740's event node. **Privacy reality:** anyone who can read a keyboard evdev node can see every keystroke — it's keylogger-capable access (https://wikilinux.org/page/evdev/). Mitigations if Jimi ever opts in: dedicated tiny reader process, counts timestamps only, codes discarded in-memory immediately, no logging, no network, source short enough to audit at a glance, udev rule scoped to the K740 only (not blanket `input` group if avoidable). Alternative with zero keystroke exposure: idle-time only (typing inferred from idle resets) — coarser but much cleaner. Recommend idle-first, evdev only if cadence proves necessary.
- **Phone coarse zones:** Android Geofencing API — enter/exit/dwell transitions, loitering delay for dwell, max 100 geofences/app, background location permission required for reliable transitions (https://developer.android.com/develop/sensors-and-location/location/battery/scenarios). Design: phone sends only zone label + transition + timestamp to selekta (local network / existing channels), never coordinates, no trail stored. Zones: Siegel / storage / plasma / errand-other. Indoor GPS drift near Siegel/storage (~1 mile apart) means generous radii + dwell timers; zone is a hint, not truth.
- **False positives & UX:** reading/thinking looks like idle; research looks like drift; a phone call looks like absence. Hence: declared quest + allowed categories + grace periods, escalation starts ambient/silent, one-tap **break / switch / stuck** always available, snooze without shame, play exempt, guard off by default outside declared blocks. ai-focus already has the check-in/stuck/switch/pause skeleton — drift sensing feeds it, doesn't replace it.

---

## 8. Safety

- **Electrical:** 5V ARGB vs 12V RGB headers — never cross-plug, never force. ARGB header budget 3A/60 LEDs (ASUS spec); count LEDs before adding strips/fans; splitters share the same budget. Power off + unplug before plugging/unplugging header loads (ASUS manual).
- **SMBus:** no blind scans/dumps; one RGB app at a time; OpenRGB detection only; udev-scoped permissions, not permanent 777; if RAM detection wedges the bus, stop and power-drain rather than retry-looping.
- **No firmware/config writes:** keyboard volatile stream only (standing brick-proof rule); OpenRGB Direct mode; no Aura hardware-mode commits, no BIOS changes for lighting's sake without Jimi's explicit go.
- **AIO alarm honesty:** pump LED red has meant trouble on this machine (Dec 25–26). Effects must never mask it: if AIO lighting is header-driven, the pump's own alarm LED (if separate) stays untouched; if pump LED is part of the synced zone, conductor needs a temperature/pump-RPM watchdog that overrides effects to solid red + alert on thermal trouble — or simpler, exclude pump LED from effects entirely. Never let pretty hide a dying pump.
- **Photosensitivity:** cap flash rates well under 3 flashes/second for large-area changes (WCAG 2.3.1/2.3.2 guidance: https://www.w3.org/WAI/WCAG21/Understanding/three-flashes.html); avoid saturated red strobing; smooth transitions by default; blackout shortcut always reachable.
- **Night/roommate/Rebel:** bulb brightness caps after hours; no sudden full-bright room flashes; effects that read as "alarm" (red pulse) reserved for actual alarms/drift-3, not decoration at 2am.

---

## 9. Ranked implementation phases (only if Jimi later says go)

1. **Read-only recon (5 min, zero risk):** `lsusb`, board/RAM identity, i2c adapter list, session type. Photo checklist below. Decides USB-vs-SMBus motherboard path and AIO family.
2. **OpenRGB detection proof:** AppImage first (no system change), udev rules per OpenRGB docs, `--list-devices`. Success = motherboard + RAM enumerated with zones. No colors changed yet.
3. **One static color:** motherboard zone dim teal, then RAM. Revert. Proves write path + permissions persist.
4. **Keyboard+case two-device effect:** KITT scanner on KB + RAM chase via SDK, foreground process, Ctrl-C clean revert. No daemon.
5. **Bulb join:** dominant-color wash at ≤0.5Hz, failure-isolated. Confirm ai-lights reachability first.
6. **Pretty pack:** Nyan, koi, nebula, crystal as conductor effects; typing-cadence input if Jimi lifts backburner.
7. **Focus guard v1:** declared quest + KWin category + idle only (no evdev, no phone), ambient escalation into ai-focus check-ins.
8. **Focus guard v2 (opt-in pieces):** evdev cadence, phone geofence zones, systemd user service for conductor+guard.

### Read-only diagnostic commands (paste later, in order)
Identity + USB (look for `0b05:1872` Aura, cooler IDs, `258a:010c` keyboard):
```bash
lsusb
```
Board/BIOS identity:
```bash
cat /sys/class/dmi/id/board_vendor /sys/class/dmi/id/board_name /sys/class/dmi/id/bios_version
```
RAM part numbers (may need sudo; read-only):
```bash
sudo dmidecode -t memory | grep -E 'Part Number|Manufacturer|Size|Locator'
```
Session type (Wayland vs X11):
```bash
echo $XDG_SESSION_TYPE; echo $XDG_CURRENT_DESKTOP
```
I2C adapters present (**list only — do not probe addresses**):
```bash
ls /dev/i2c-* 2>/dev/null; lsmod | grep -E 'i2c_(dev|i801|nct6775)'
```
Only after an install decision, OpenRGB detection:
```bash
openrgb --list-devices
```
(AppImage/Flatpak equivalents: `./OpenRGB*.AppImage --list-devices` / `flatpak run org.openrgb.OpenRGB --list-devices`.)

Explicitly **not** in the paste list: `i2cdetect -y <bus>`, `i2cdump`, `chmod 777 /dev/i2c-*`, kernel patching, BIOS changes. Those need a separate explicit conversation.

### Photo checklist (side panel off, machine as-is)
- [ ] Pump block top + sides: logo/model/ports
- [ ] Every cable from pump and radiator fans, followed to its header (silkscreen names visible)
- [ ] Motherboard RGB/ARGB headers: what's plugged in, cable colors/pin counts
- [ ] RAM stick labels (part number) — one stick is enough
- [ ] Wide shot of case interior for zone mapping
- [ ] Any inline LED controller/hub/remote receiver in the case

---

## 10. Creative section — stuff that hasn't occurred to you yet

Hardware budget: only what Jimi already has or has mentioned — K740, case LEDs (board/RAM/AIO), AiDot bulb A1, selekta itself, phone, and the addressable strips bought years ago (specs/location unknown; ideas below note "if strips surface" and don't depend on them). Ranked by delight × feasibility ÷ annoyance.

### Tier S — high delight, easy, low annoyance
1. **MiTSUMi presence** — the local AI gets a body language. Idle: slow nebula breathing on RAM. Thinking/generating: KB shimmer travels toward Enter, RAM bars fill like a progress meter. Done: soft green sweep. Error/stuck: amber, not red. You can tell from across the room whether she's working, waiting, or done — glasses-off readable. *Delight high, feasibility high (conductor + a status file/socket ai-menu writes), annoyance low if dim.*
2. **Glasses-off clock** — KB shows time as big block digits (20×6 fits HH:MM), bulb color = time-of-day gradient (dawn gold → noon white → dusk orange → night deep blue). Wake-up ramp: bulb + case slowly brighten over 20 min before target wake, KB counts down. Sleep wind-down: everything warms and dims on a schedule, final state near-black with one dim "star" key. *Feasibility high, annoyance low, genuinely useful while glasses are AWOL.*
3. **Rebel homecoming / door ritual** — phone geofence "arriving Siegel" (or manual tap) triggers a warm welcome wash: bulb warm, KB spells REBEL with a paw-print sprite, case amber glow. Leaving: cool blue "see you later" fade. Also a "Rebel needs out" gentle reminder state after X hours home — soft green pulse on one KB corner, dismissible, never nagging twice. *Delight high, feasibility medium (geofence or manual), annoyance low.*
4. **DnB visualizer, properly** — real audio-reactive: KB spectrum bars / waveform, RAM as VU meters, ARGB strobe-free beat pulse (≤3Hz cap, brightness-scaled), bulb sub-bass wash. Amen-break mode at 174 BPM with scanner sync. PipeWire monitor source, local only. *Delight very high for a DnB DJ, feasibility medium, annoyance medium (cap brightness, easy off).*
5. **System vitals as ambient art** — CPU temp = case color temperature (cool blue → warm amber; red reserved for real thermal alarm, §8), GPU load = RAM bar fill, download progress = KB progress bar, plasma/job/storage countdowns as shrinking light bars. The rig becomes a dashboard you read peripherally. *Feasibility high, annoyance low if subtle.*

### Tier A — delightful, moderate effort
6. **Weather window** — KB pixel weather icon + temp digits, bulb = sky color, rain effect on KB when it's actually raining, heat shimmer in Vegas summer. Morning glance = forecast. *Needs a weather API pull; cache hourly.*
7. **Phone alerts with privacy** — call/text/WhatsApp category → distinct gentle pattern (KB corner icon + bulb tint), **never content, never sender** on the lights. Critical-only mode at night. Sale-alert state for For Sale chat. *Feasibility medium (phone→selekta local ping), annoyance risk managed by category whitelist.*
8. **Body-double rituals** — quest start: lights "arm" with a rising sweep + ai-focus spoken start. Pomodoro-style focus/break color states. Quest complete: confetti on KB, bulb celebration wash, RPG points tally displayed as light bars ("video game my life" made physical). Day-close: "the day is counted" dimming ceremony. *Feasibility high once conductor+ai-focus talk; delight high.*
9. **Game companion** — health/mana bars on RAM, KB underglow by game zone/mood, boss-fight red edges (capped flash), Steam achievement flash. Manual profiles per game first; screen-color sampling later only if wanted (privacy: local sampling, no recording). *Feasibility medium, annoyance low.*
10. **Tarot / mood oracle** — pull a card, KB renders pixel suit/arcana glyph, case+bulb take the card's palette for the evening. Ambient mood presets: "punk rock museum," "desert night," "Tokyo rain," "cathedral," tied to ai-bedtime stories (bulb = story lighting, KB = chapter glyphs). *Feasibility high, delight personal.*

### Tier B — fun, more work or more annoyance risk
11. **Doorbell / knock detector** — phone or mic-based knock detection → KB flashes a door icon, bulb pulses. Useful with headphones on; false positives from Rebel/desk bumps are the risk. *Feasibility medium-low, annoyance medium.*
12. **Plasma/body signals** — hydration reminder as a slowly draining blue bar (opt-in, dismissible — respects the no-timer-pings rule, so only inside declared focus blocks), posture/stretch break state tied to ai-focus breaks, medication-style reminders if ever wanted. *Only with explicit opt-in per signal.*
13. **Social presence (opt-in, coarse)** — "in a call / do not disturb" state auto from mic-in-use; "streaming/recording" red tally; visitor mode: tasteful static scene, guard off. *Feasibility medium.*
14. **If the addressable strips surface** — under-desk glow synced to case, Rebel's corner night-light (dim warm, motion-free), hallway path light at night via bulb+strip. Only if they're found in normal storage sorting; not a search mission.
15. **Seasonal / Vegas modes** — Halloween haunted village, Christmas, Fourth of July (flash-capped), CES week "booth demo" attract mode, birthday mode for Rebel. *Pure delight, trivial once effects exist.*

**Annoyance guardrails for all of it:** global dimmer + blackout shortcut, night caps, one "calm" default scene, every ambient signal dismissible and never repeating louder, red reserved for alarms, nothing that talks unless asked.

---

## 11. Unknowns and what would change the verdict

- `lsusb` shows no Aura USB device → motherboard falls to SMBus path; still doable (Bazzite i2c drivers help) but risk/effort up, RAM and motherboard then share the careful-SMBus regime.
- RAM part number turns out non-RGB or a controller OpenRGB doesn't know → RAM drops out; keyboard+board+bulb sync still worthwhile.
- AIO is button/Molex-dumb → excluded from cast; set static and forget. AIO is USB with unsupported model → liquidctl check, else excluded.
- Bulb unreachable on house Wi-Fi (AP isolation) → bulb waits for Jimi's own router (already on storage grab list); conductor design already isolates bulb failure.
- OpenRGB Flatpak sandbox blocks SMBus → use AppImage; no verdict change.
- ENE RAM wedged/non-detecting → power drain ritual; if persistent, RAM excluded rather than escalating SMBus probing.

## Sources
- ASUS ROG Strix Z390-E Gaming product page (headers, specs): https://rog.asus.com/us/motherboards/rog-strix/rog-strix-z390-e-gaming-model/
- Z390-E manual E14841 (header names, power-off warning): https://data2.manualslib.com/cpdf/31/153/15224/d3850e.pdf
- OpenRGB wiki (SMBus access, warnings, SDK): https://openrgb-wiki.readthedocs.io/en/latest/
- OpenRGB supported devices: https://openrgb-wiki.readthedocs.io/en/latest/Supported-Devices/
- OpenRGB SDK overview: https://openrgb.org/sdk.html
- Z390-E owner OpenRGB report (forum): https://rog-forum.asus.com/t5/armoury-crate/armoury-crate-v4-1-6-0-report-here-if-any-issues/m-p/867428
- Aura USB generations/protocol notes: https://github.com/hyperb1iss/hypercolor/blob/HEAD/docs/specs/24-asus-aura-protocol-driver.md
- Linux Aura tool, same-protocol IDs: https://github.com/Sys64k/caselight
- `0b05:1872` hardware probes: https://linux-hardware.org/?id=usb:0b05-1872&page=1
- Bazzite package layering docs: https://docs.bazzite.gg/Installing_and_Managing_Software/rpm-ostree/
- Bazzite README (in-image OpenRGB i2c drivers): https://github.com/ublue-os/bazzite
- OpenRGB Flatpak notes/sandbox limits: https://github.com/flathub/org.openrgb.OpenRGB
- Fedora openrgb package: https://packages.fedoraproject.org/pkgs/openrgb/openrgb/
- liquidctl supported devices: https://github.com/liquidctl/liquidctl
- KWin scripting API: http://develop-kde-org.melissaautumn.com/docs/plasma/kwin/api/
- evdev permissions/privacy: https://wikilinux.org/page/evdev/
- Android geofencing scenarios: https://developer.android.com/develop/sensors-and-location/location/battery/scenarios
- WCAG three-flashes guidance: https://www.w3.org/WAI/WCAG21/Understanding/three-flashes.html
- KitGuru Z390-E review (onboard zone/headers): https://www.kitguru.net/components/motherboard/ryan-martin/asus-rog-strix-z390-e-gaming-motherboard-review/3/
