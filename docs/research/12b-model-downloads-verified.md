# 12B ERP-tier model downloads — VERIFIED 2026-10-10

Both repos confirmed by opening the live Hugging Face files pages (not search snippets).
These are batched with the install-session downloads per Jimi's call (one download run, not two).
Target hardware note: both Q5_K_M files are ~8.73 GB — fits the RTX 3060 12 GB at moderate context per the earlier stack research (12B Q5 + Kokoro-on-CPU combo; 12B + XTTS + Whisper-large would OOM).

---

## 1. Rocinante 12B v1.1

**⚠️ Attribution correction:** Rocinante 12B v1.1 is by **TheDrummer** (BeaverAI) — NOT Sao10K.
Original (full weights): `TheDrummer/Rocinante-12B-v1.1` — v1.1 exists exactly as named.

**Recommended GGUF repo (files page verified): `mradermacher/Rocinante-12B-v1.1-GGUF`**
- Q5_K_M: `Rocinante-12B-v1.1.Q5_K_M.gguf` — **8.73 GB**
- Q4_K_M (fallback): `Rocinante-12B-v1.1.Q4_K_M.gguf` — **7.48 GB**
- ⚠️ mradermacher uses a DOT before the quant suffix (`...v1.1.Q5_K_M.gguf`), not a dash. Copy the filename exactly.
- Also in repo: Q5_K_S 8.52 GB, Q6_K 10.1 GB, Q8_0 13 GB, IQ4_XS 6.8 GB.

```bash
hf download mradermacher/Rocinante-12B-v1.1-GGUF Rocinante-12B-v1.1.Q5_K_M.gguf --local-dir ~/ai/models
```

Fallback quant:

```bash
hf download mradermacher/Rocinante-12B-v1.1-GGUF Rocinante-12B-v1.1.Q4_K_M.gguf --local-dir ~/ai/models
```

**Author's own GGUF repo also exists:** `TheDrummer/Rocinante-12B-v1.1-GGUF` (self-linked as the official GGUF from the original model card). Its file listing would not render through the text fetcher during verification, so exact filenames there are UNCONFIRMED — use the mradermacher repo above, whose files were read directly.

**Do not confuse with:** `bartowski/TheDrummer_Rocinante-X-12B-v1-GGUF` — that's "Rocinante-X", a separate spicier variant at v1, not Rocinante 12B v1.1.

---

## 2. Magnum v4 12B

Original (full weights): `anthracite-org/magnum-v4-12b` — v4 exists exactly as named.

**Recommended GGUF repo (files page verified): `bartowski/magnum-v4-12b-GGUF`** (imatrix quants)
- Q5_K_M: `magnum-v4-12b-Q5_K_M.gguf` — **8.73 GB**
- Q4_K_M (fallback): `magnum-v4-12b-Q4_K_M.gguf` — **7.48 GB**
- Also in repo: Q5_K_L 9.14 GB, Q6_K 10.1 GB, Q8_0 13 GB.

```bash
hf download bartowski/magnum-v4-12b-GGUF magnum-v4-12b-Q5_K_M.gguf --local-dir ~/ai/models
```

Fallback quant:

```bash
hf download bartowski/magnum-v4-12b-GGUF magnum-v4-12b-Q4_K_M.gguf --local-dir ~/ai/models
```

Alternative GGUF repo: `mradermacher/magnum-v4-12b-GGUF` (static quants; same filenames, sizes listed as 8.8 / 7.6 GB in its README table). The bartowski repo above is the primary recommendation because its files page was read directly.

---

## Download order note
Per the roadmap decision (2026-10-10): these download **in the same session** as the KoboldCpp + SillyTavern install, batched so Jimi's connection only gets clogged once. Use the `hf download` CLI (installed on selekta during the 8B saga; needs `PATH=$HOME/.local/bin`) — curl resume does NOT work on HF Xet storage.
