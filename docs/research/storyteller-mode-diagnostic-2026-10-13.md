# Card-forge storyteller mode — diagnostic pack (prepared 2026-10-13)

Symptom (Jimi, 2026-10-13): storyteller mode "does not seem to work" on a
forged card. Not yet diagnosed which of the two failure shapes it is.

Card design on record (~/workspace/local-ai/story-to-st-card-prompt.md):
dual-mode — storyteller is the default/primary mode, character mode is
entered when {{user}} says "character mode", and the card is supposed to
honor the active mode until switched. Mode rules live in the description,
the post-history instructions, and the example dialogues (which include
one storyteller exchange and one character exchange after a switch line).

## Three tests, in order (~5 minutes at the box, fresh chat each time)

Test A — default mode, fresh chat
Start a brand-new chat with the forged card. Send one steering line.
PASS: reply narrates the scene and hands back something to steer with.
FAIL (no narration at all / card acts as a character from line one):
the mode text in the card itself is too weak — go to Fix 1.

Test B — switch away and back
In the same chat: say "character mode", exchange 2–3 replies, then say
"storyteller mode".
PASS: narration resumes. FAIL (stays in character voice): this is
transcript momentum, not card text — the model's recent history
outweighs the instruction. Go to Fix 2.

Test C — switch phrase exactness
Try the exact phrases from the card ("character mode" / "storyteller
mode") versus a natural sentence ("switch back to storyteller").
If only the exact phrase works, that's expected behavior for this
design, not a bug — note it and move on.

## Fixes, matched to the test that failed

Fix 1 (Test A failed — strengthen the card):
- Move the mode rule to the TOP of the system prompt / post-history
  instructions, stated as the first directive, not buried after
  personality text.
- Add one more storyteller-mode example exchange so examples are not
  50/50 between modes (examples teach louder than instructions).
- Re-forge one card with the strengthened prompt and re-run Test A
  before touching the whole batch.

Fix 2 (Test B failed — momentum):
- After switching back, start a fresh chat for storyteller sessions
  (cheap, works today), OR
- Use SillyTavern's author's note / a lorebook entry keyed on
  "storyteller mode" that re-asserts narration rules when the phrase
  appears.

## What to report back
Which test failed (A, B, or C) and one pasted reply from the failing
test. That single paste decides Fix 1 vs Fix 2 — no guessing either way.
