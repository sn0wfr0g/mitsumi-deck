# ai-kbd — brick-proof K740 probe

Read-only probe for Redragon Dharma 98 (K740BG-RGB, 258a:010c).
Only documented READ commands (0x84 config, 0x8a color table) can be
sent; send_feature() hard-refuses every other command byte. No writes,
no reset, no keybinds, no firmware, no direct stream in this build.

    ai-kbd probe      # descriptor check + config read + trailer check
    ai-kbd snapshot   # save config + color table reads

Needs the udev uaccess rule printed by install.sh, then replug.
Research: ../k740/RESEARCH.md
