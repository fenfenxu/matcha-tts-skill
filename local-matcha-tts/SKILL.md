---
name: local-matcha-tts
description: Generate Mandarin, English, or mixed Chinese-English speech as local WAV files using a single offline Matcha-TTS voice. Use for reading aloud, narration, checking local setup, managing model residency or saved audio, and benchmarking speech synthesis on macOS, Windows, or Linux.
license: MIT
---

# Local Matcha TTS

Use the bundled `scripts/tts.py` with the bilingual `matcha-icefall-zh-en` model. Run commands from this skill directory or use an absolute script path. Use native 64-bit Python 3.11 or 3.12, preferably arm64 on Apple Silicon. Replace `python3` with `py -3.12` on Windows. For platform paths, installation details and troubleshooting, see [platforms and setup](references/platforms.md).

## First use

1. Run `python3 scripts/tts.py doctor`. Inspect `model_ready`, `runtime_ready`, `noncommercial_accepted`, `config` and `resident_model`. This check does not download anything or start the service.
2. If setup is needed, explain the local virtual environment, model download, matching 16 kHz vocoder and storage location. The code license does not establish commercial rights to the checkpoint or training data. Confirm non-commercial testing and download authorization, then run `python3 scripts/tts.py setup --accept-noncommercial`. Check `doctor` again. Reuse a ready installation.
3. If a legacy Mandarin-only service is running, use `--cold` or stop it before using the bilingual service. Never send mixed-language text to the old checkpoint.

## Read text

- Preserve wording, spelling, English words, identifiers, acronyms, capitalization and punctuation. Never silently translate, expand, skip, split or phonetically rewrite a term. Some short English words, names and technical terms can sound inaccurate. Only use `--pronunciation-file` with [literal mappings approved by the user](references/platforms.md#pronunciation-overrides).
- Pass arbitrary text via an existing UTF-8 file or standard input. Keep user text out of shell code. For long documents, split at sentence boundaries into chunks of at most 3,000 characters without changing wording.
- Run `python3 scripts/tts.py speak --text-file /path/input.txt`. Use `--output /path/output.wav` for a requested destination. Use `--overwrite` only to replace an intended output, and `--play` only for requested playback. Speed defaults to 1.0 and supports 0.7–1.4.
- Return the actual `output` path. Verify a nonempty 16 kHz mono PCM WAV. When pronunciation matters, listen or ask the user to check it. Technical validation alone cannot establish pronunciation quality.
- Without a destination, the CLI creates a unique WAV in the local `outputs` folder. Use `python3 scripts/tts.py history --limit 10` to find recent default files. Custom files outside that folder are not indexed. The skill saves no separate transcript or request database.

## Manage local resources

- `auto` is the default. The first request starts a loopback-only worker that exits after 600 idle seconds. Repeated requests reuse the loaded model. Explain this on first use. For one-shot use or environments that prohibit background services, use `speak --cold`. Never bypass execution or network restrictions.
- Use `config` to read preferences. Use `config --mode cold`, `config --mode auto --idle-timeout 600` or `config --reset` only for a requested persistent change. For a single request, use `speak --mode auto` or `speak --mode cold` without changing preferences. A timeout of 0 disables expiry and should only be set on explicit request.
- `status` checks a live worker without prolonging its lifetime. `stop` releases it. `start` preloads explicitly and `serve` runs in the foreground. See [service behavior](references/platforms.md#service-behavior).
- For measurements, run `python3 scripts/tts.py bench --threads 4`. Report hardware, initialization, first and warm inference, real-time factor, idle CPU and RSS, and sampled peak RSS. A CPU reading of 100% means one logical core.
