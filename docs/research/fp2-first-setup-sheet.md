# Aqara FP2 — First Setup Sheet (no Apple, no Home Assistant yet)

Prepared 2026-10-15 evening. For the FP2 Jimi brought home from storage today.
Goal of this first session: prove the sensor works in his corner of Russ's place,
with ONE useful automation. Everything else (Home Assistant, Nike presence) is later.

## What you need in hand — check these off first
- [ ] The FP2 + its USB-C cable (Jimi confirmed he has a cable)
- [ ] A 5V / 1A USB power adapter — the adapter is NOT in the FP2 box. Any plain
      phone brick that outputs 5V/1A works. Cable alone into a random USB port
      may under-power it; use a wall brick.
- [ ] Phone with the Aqara Home app (Android is fine — there is no Apple-only FP2)
- [ ] The Wi-Fi password for Russ's 2.4 GHz network (FP2 is 2.4 GHz ONLY)

## Mounting — temporary, shared house rules
- Wall-mount, aimed only at YOUR corner/area — desk, bed, door of your space.
  It's mmWave radar, not a camera, but keep its field on your area anyway.
- Do NOT screw anything in. Under 2 m height, the included metal plate + sticker
  mount is the manual's method — removable, no damage.
- Pick the spot BEFORE you build zones. Moving the sensor after zoning wipes
  the zone work — you'd have to redo it.
- Keep it within about 6 m / 19 ft of the router if you can, for a stable link.

## Setup, in order (do not skip the firmware step)
1. Plug the FP2 into the wall brick. Let it boot.
2. In Aqara Home: add device → FP2 → join the 2.4 GHz Wi-Fi.
   - If binding fails, the usual culprits are: 5 GHz network selected, special
     characters in the Wi-Fi name/password, or router AP isolation.
3. Update the firmware FIRST, before calibrating or zoning.
4. Empty-room calibration: everyone (including Rebel) out of its field, then
   run the app's calibration / "reset absent state" in the sensor's settings.
   This teaches it what "nobody here" looks like and cuts false readings.
5. Build only THREE zones to start: Desk / Bed / Door. Not 30. You can add
   zones later without starting over, as long as the sensor doesn't move.
6. Rebel filtering: mark low/floor areas as interference zones and set the
   filter height so a dog moving on the floor doesn't register as a person.

## Three 5-minute tests (this is the whole proof)
- [ ] Sit-still test: sit at the desk, barely move, 5 minutes. It should keep
      showing you present the whole time (this is the thing PIR sensors fail).
- [ ] Empty test: leave the area 5 minutes. It should clear to absent.
- [ ] Rebel test: Rebel in the area, you out, 5 minutes. Note honestly whether
      he registers. If he does, adjust filter height / interference zones once
      and retest. That result is real data for the later Nike presence phase.

## The one automation for tonight
- IF: presence detected in your area, WHILE: you are out
- THEN: Aqara Home notification to your phone
That's the room-sentinel. Runs from the app alone, no hub, no Apple, no HA.
Add nothing else tonight — one working automation beats five half-set ones.

## Later (not tonight)
- Home Assistant adds the FP2 directly via its HomeKit Controller integration —
  despite the name, that runs entirely inside HA. No Apple hardware needed.
- In that phase it becomes the desk-ritual sensor for Nike: desk zone occupied
  = selekta stack wakes / Nike knows you're at the desk vs. in bed vs. gone.

## If it gets stuck
- Reset network: long-press the reset button ~10 seconds.
- Full factory reset: press the reset button 10 times in succession
  (clears ALL settings and zones — last resort only).

Specs grounding this sheet: FP2 models PS-S02D/PS-S02E; wall-mount detection
~8 m radial, 120° horizontal, up to 5 targets; up to 30 zones; Wi-Fi 2.4 GHz
802.11 b/g/n; power DC 5V 1A via USB-C; no Aqara hub required.
