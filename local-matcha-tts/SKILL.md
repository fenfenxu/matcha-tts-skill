---
name: local-matcha-tts
description: Generate Mandarin, English, or mixed Chinese-English speech as local WAV files using a single offline Matcha-TTS voice. Use for reading aloud, narration, checking local setup, finding saved audio, and benchmarking speech synthesis on macOS, Windows, or Linux.
license: MIT
---

# Local Matcha TTS

Use the bundled `scripts/tts.py` with the bilingual `matcha-icefall-zh-en` model. Run commands from this skill directory or use an absolute script path. Use native 64-bit Python 3.11 or 3.12, preferably arm64 on Apple Silicon. Replace `python3` with `py -3.12` on Windows. For platform paths, installation details and troubleshooting, see [platforms and setup](references/platforms.md).

## First use

1. Run `python3 scripts/tts.py doctor`. Inspect `model_ready`, `runtime_ready` and `noncommercial_accepted`. This check does not download anything.
2. If setup is needed, explain the local virtual environment, model download, matching 16 kHz vocoder and storage location. The code license does not establish commercial rights to the checkpoint or training data. Confirm non-commercial testing and download authorization, then run `python3 scripts/tts.py setup --accept-noncommercial`. Check `doctor` again. Reuse a ready installation.

## Read text

Each call loads the cached model, generates a WAV and exits. No background service or mode selection is needed.

- Preserve wording, spelling, English words, identifiers, acronyms, capitalization and punctuation. Never silently translate, expand, skip, split or phonetically rewrite a term. Some short English words, names and technical terms can sound inaccurate. Only use `--pronunciation-file` with [literal mappings approved by the user](references/platforms.md#pronunciation-overrides).
- Pass arbitrary text via an existing UTF-8 file or standard input. Keep user text out of shell code. For long documents, split at sentence boundaries into chunks of at most 3,000 characters without changing wording.
- Run `python3 scripts/tts.py speak --text-file /path/input.txt`. Use `--output /path/output.wav` for a requested destination. Use `--overwrite` only to replace an intended output, and `--play` only for requested playback. Speed defaults to 1.0 and supports 0.7–1.4.
- Return the actual `output` path. Verify a nonempty 16 kHz mono PCM WAV. When pronunciation matters, listen or ask the user to check it. Technical validation alone cannot establish pronunciation quality.
- Without a destination, the CLI creates a unique WAV in the local `outputs` folder. Use `python3 scripts/tts.py history --limit 10` to find recent default files. Custom files outside that folder are not indexed. The skill saves no separate transcript or request database.

## Measure synthesis speed

For performance questions, run `python3 scripts/tts.py bench --threads 4`. Report the hardware, model load time, synthesis time, audio duration and real-time factor. The real-time factor includes loading and synthesis.
