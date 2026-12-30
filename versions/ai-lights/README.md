# ai-lights

Control the AiDot A19 from selekta. Cloud login (ayeohtea@gmail.com) fetches
device list + local keys via python-aidot 0.3.59; commands go over the LAN.

Install: `./install.sh` (venv in ~/.local/share/ai-lights, wrapper ~/.local/bin/ai-lights, .old backups on replace).
Setup once: `ai-lights setup` — type the AiDot password on selekta only; config ~/.config/ai-lights/config.json (0600).

Commands: `menu | status | on | off | toggle | brightness 1-100 | color <name|#hex|r g b> | temp <warm|neutral|cool|Kelvin> | scene <work|movie|bedtime|night|blackout>`

Deck wiring (l = Lights in MiTSUMi) comes after live bulb control is proven.
Tests: `python3 test_ai_lights.py` (offline fakes, 8 tests).
